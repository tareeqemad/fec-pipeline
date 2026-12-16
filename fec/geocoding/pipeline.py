"""Find map points for the cleaned addresses: the cache first, the Census batch, then OpenStreetMap one by one.

Run: python geocode.py
     python geocode.py --cache-only   asks no map service: an address the cache lacks stays without a point
                                      (the check on GitHub runs this way)

Steps, in order (main):
    1. read_pipeline_csv       data/output/contributions_cleaned.csv
    2. read_geocode_cache      data/cache/geocode_cache.json: the answer of every earlier lookup, by address
    3. geocode_addresses       check new addresses with the Census batch (check_with_census), then look up in
                               OpenStreetMap what it did not place (providers.py), and save the cache; with
                               --cache-only, only count them
    4. apply_coordinates       latitude and longitude from the cache, when accepted_coordinates accepts the point;
                               a filing abroad (state ZZ) stays empty
    5. write_address_review    data/reports/address_review.csv: the addresses no map found (no_map), and one
                               donor's house number filed under two places that the pass by donor
                               (fec/cleaning/addresses/donor_addresses.py) did not join (two_streets: a slip, E and
                               W, a number split by a space, a move, one street under two ZIPs), with the distance
                               of their points. A decision is a row of data/rules/address_rules.csv: a fix, or a
                               left_as_filed row, which takes the address (no other_street) or the house pair
                               (other_street, and other_zip when the ZIPs differ, for the donor of anchor_sub_id)
                               off the list
    6. write_csv_atomic        save the CSV with the coordinates, once the columns clean.py wrote are found
                               as they were read (_clean_columns_as_text)
"""

import argparse
import json
import re
import sys
import time
from itertools import combinations

import numpy as np
import pandas as pd

from fec.cleaning.addresses.donor_addresses import house_number
from fec.common.columns import CLEAN_COLUMNS, LOADED_COLUMNS, ContractError, check_input
from fec.common.files import read_pipeline_csv, write_csv_atomic, write_json_atomic
from fec.common.log import get_logger
from fec.common.places import US_STATE_BBOX, US_STATES, US_TERRITORIES, address_keys, distance_km, is_abroad
from fec.common.settings import ADDRESS_REVIEW_CSV, CLEANED_CSV, GEOCODE_CACHE_JSON, PROJECT_ROOT, load_env
from fec.common.text import filled_text
from fec.common.words import words
from fec.geocoding.providers import CENSUS_BATCH_SIZE, GeocoderUnavailableError, census_batch, nominatim
from fec.rules import read_rule_rows, rows_of

logger = get_logger(__name__)

# Cache sources that place a point at the street address itself.
STREET_LEVEL_SOURCES = words("street_level_geocode_sources")

SAVE_CACHE_EVERY = 50
# The Census answers for an address it did not find exactly where it was filed.
CENSUS_MISSES = ("Non_Exact", "Tie", "No_Match")
REVIEW_PLACE = ["reason", "street", "city", "state", "zip", "lookup_status", "census_check", "census_address"]
REVIEW_COLUMNS = [*REVIEW_PLACE, "filings", "donor_keys", "sub_id", "other_street", "other_zip", "other_filings"]
REVIEW_COLUMNS += ["other_sub_id", "km_apart"]


def read_geocode_cache() -> dict:
    """Read the cache of every earlier lookup by address "street|city|state|zip", or empty on a first run.

    An entry holds a point (lat, lng, country) and its source, the service or person that placed it; the Census
    batch check (census_check, and census_address when the Census corrected the address); and lookup_status, how
    the last lookup one by one ended (found, not_found, transient_fail). An entry without a point has no source.
    """
    if not GEOCODE_CACHE_JSON.exists():
        return {}
    return json.loads(GEOCODE_CACHE_JSON.read_text(encoding="utf-8"))


def can_have_point(key: str) -> bool:
    """Return whether the address of a cache key (street|city|state|zip) is a US street a map can place.

    Not an empty street, a PO box, a street starting with punctuation (#10 MAIN ST) or a house number alone
    (2655), which names no street: a lookup would return some other street's house with that number. An address
    abroad gets no map point.
    """
    street, _, state, _ = key.split("|")
    street = street.strip()
    is_po_box = re.match(r"^P[.\s]*O[.\s]*BOX\b", street, re.IGNORECASE)
    starts_with_punctuation = re.match(r"^[^A-Z0-9\s]+\d", street, re.IGNORECASE)
    is_street = bool(street) and not street.isdigit() and not is_po_box and not starts_with_punctuation
    return is_street and state.strip().upper() in US_STATES


def accepted_coordinates(key: str, entry: dict | None) -> tuple[float, float] | None:
    """Return the (lat, lng) of a cache entry, or None when the address or the point fails a check.

    The point must come from a source that places the street address itself, and lie in the US (or the
    territory) within one degree of the state's bounding box.
    """
    if not entry or entry.get("lat") is None or entry.get("lng") is None:
        return None
    if entry.get("source") not in STREET_LEVEL_SOURCES or key.count("|") != 3 or not can_have_point(key):
        return None
    state = key.split("|")[2].strip().upper()
    lat, lng = float(entry["lat"]), float(entry["lng"])
    country = (entry.get("country") or "US").upper()
    south, north, west, east = US_STATE_BBOX[state]
    in_state = south - 1 <= lat <= north + 1 and west - 1 <= lng <= east + 1
    in_us = country == "US" or (state in US_TERRITORIES and country == state)
    return (lat, lng) if in_us and in_state else None


def _needs_lookup(key: str, entry: dict | None) -> bool:
    # An address no lookup found is not asked again; one the services could not answer is.
    if accepted_coordinates(key, entry) is not None:
        return False
    return (entry or {}).get("lookup_status") != "not_found"


def _look_up_and_record(key: str, cache: dict) -> str:
    street, city, state, zipcode = key.split("|")
    try:
        entry = nominatim(street, city, state, zipcode)
    except GeocoderUnavailableError as error:
        logger.debug("Geocoding unavailable for %s: %s", key, error)
        entry, outcome = None, "transient_fail"
    else:
        entry = entry if accepted_coordinates(key, entry) is not None else None
        outcome = "found" if entry else "not_found"
    # A point an earlier run stored is kept when this lookup finds none.
    cache[key] = {**cache.get(key, {}), **(entry or {}), "lookup_status": outcome}
    return outcome


def check_with_census(keys: list[str], cache: dict) -> None:
    """Check with the Census batch every address the cache holds no Census check for.

    The answer is kept in the cache entry (census_check, and census_address when the Census corrected the
    address). An address with no accepted point yet, one an earlier lookup did not find included, takes the Census
    point; a point an earlier lookup found is kept.
    """
    unchecked = [key for key in keys if "census_check" not in cache.get(key, {})]
    for start in range(0, len(unchecked), CENSUS_BATCH_SIZE):
        batch = unchecked[start : start + CENSUS_BATCH_SIZE]
        try:
            checks = census_batch(batch)
        except GeocoderUnavailableError as error:
            logger.warning("WARNING: Census batch check unavailable (%s); the rest are looked up one by one", error)
            return
        for key, check in checks.items():
            _record_census_check(key, check, cache)
        if checks:
            write_json_atomic(GEOCODE_CACHE_JSON, cache, ensure_ascii=False)
        logger.info("Census batch check: %s of %s addresses", f"{start + len(batch):,}", f"{len(unchecked):,}")


def _record_census_check(key: str, check: dict, cache: dict) -> None:
    entry = dict(cache.get(key) or {})
    point = {"lat": check.get("lat"), "lng": check.get("lng"), "source": "census", "country": "US"}
    if accepted_coordinates(key, entry) is None and accepted_coordinates(key, point) is not None:
        entry.update(point)
    entry["census_check"] = check["census_check"]
    # Only an address the Census corrected keeps what the Census found, for the review list.
    if check["census_check"] == "Non_Exact":
        entry["census_address"] = check["census_address"]
    cache[key] = entry


def geocode_addresses(df: pd.DataFrame, cache: dict, cache_only: bool = False) -> None:
    """Check new addresses with the Census batch, then look up in OpenStreetMap what it did not place.

    The cache is saved as the lookups go. With cache_only, nothing is asked and the cache is not written: the
    addresses a lookup would ask about are only counted.
    """
    keys = address_keys(df)[~is_abroad(df)]
    keys = [key for key in keys.unique() if can_have_point(key)]
    if not cache_only:
        check_with_census(keys, cache)
    todo = [key for key in keys if _needs_lookup(key, cache.get(key))]
    remaining = "not looked up (--cache-only)" if cache_only else "remaining"
    logger.info(
        "Addresses: %s | cached: %s | %s: %s",
        f"{len(keys):,}",
        f"{len(keys) - len(todo):,}",
        remaining,
        f"{len(todo):,}",
    )
    if cache_only or not todo:
        return
    counts = {"found": 0, "not_found": 0, "transient_fail": 0}
    outcomes = "found: %s | not found: %s | retry later: %s"
    try:
        for done, key in enumerate(todo, 1):
            counts[_look_up_and_record(key, cache)] += 1
            if done % SAVE_CACHE_EVERY == 0:
                write_json_atomic(GEOCODE_CACHE_JSON, cache, ensure_ascii=False)
                logger.info("[%s/%s] " + outcomes, done, len(todo), *counts.values())
    finally:
        write_json_atomic(GEOCODE_CACHE_JSON, cache, ensure_ascii=False)
    logger.info("Lookups finished: %s | " + outcomes, len(todo), *counts.values())


def apply_coordinates(df: pd.DataFrame, cache: dict) -> pd.DataFrame:
    """Set latitude and longitude from the accepted cache entries; a filing abroad (state ZZ) stays empty."""
    keys = address_keys(df)
    latitudes, longitudes = {}, {}
    for key in keys.unique():
        point = accepted_coordinates(key, cache.get(key))
        if point is not None:
            latitudes[key], longitudes[key] = point
    df["latitude"] = keys.map(latitudes).astype(float)
    df["longitude"] = keys.map(longitudes).astype(float)
    df.loc[is_abroad(df), ["latitude", "longitude"]] = np.nan
    return df


def write_address_review(df: pd.DataFrame, cache: dict, left_as_filed: tuple[dict, ...]) -> None:
    """Write the addresses no map found and the houses one donor files under two places, for a person to read."""
    rows = [*_addresses_no_map_found(df, cache, left_as_filed), *_houses_under_two_places(df, cache, left_as_filed)]
    write_csv_atomic(pd.DataFrame(rows, columns=REVIEW_COLUMNS), ADDRESS_REVIEW_CSV)
    if rows:
        logger.info("Addresses for review: %s (%s)", f"{len(rows):,}", ADDRESS_REVIEW_CSV.name)


def _what_the_census_read(entry: dict) -> list:
    return [entry.get("lookup_status", ""), entry.get("census_check", ""), entry.get("census_address", "")]


def _addresses_no_map_found(df: pd.DataFrame, cache: dict, left_as_filed: tuple[dict, ...]) -> list[list]:
    # An address OpenStreetMap or Google placed at its house number exists, even when the Census writes it another
    # way (2165 MAYA PALM DR E for 2165 E MAYA PALM DR) or does not know it.
    keys = address_keys(df)[~is_abroad(df)]
    filings = keys.value_counts()
    read = {"|".join((row["street"], row["city"], row["state"], row["zip"])) for row in left_as_filed}
    first_sub_id = df.loc[keys.index, "sub_id"].groupby(keys).first()
    donors = df.loc[keys.index, "donor_key"].groupby(keys).agg(lambda found: " ".join(sorted(set(found))))
    rows = []
    for key in filings.index:
        entry = cache.get(key, {})
        missed = entry.get("lookup_status") == "not_found" or entry.get("census_check") in CENSUS_MISSES
        if missed and can_have_point(key) and key not in read and accepted_coordinates(key, entry) is None:
            found_by = [filings[key], donors[key], first_sub_id[key]]
            rows.append(["no_map", *key.split("|"), *_what_the_census_read(entry), *found_by, "", "", "", "", ""])
    return rows


def _one_house_number(street_a: str, street_b: str) -> bool:
    # Two streets filed at one house number: the same first number, or the same digits read across a space (10 17
    # GREENTREE DR and 1017 GREENTREE DR). Only a listing: nothing is joined by it.
    numbers = (house_number(street_a), house_number(street_b))
    digits = [re.sub(r"\D", "", re.match(r"[\d\s-]*", street).group()) for street in (street_a, street_b)]
    return all(numbers) and (numbers[0] == numbers[1] or digits[0] == digits[1])


def _km_apart(filed_a: pd.DataFrame, filed_b: pd.DataFrame) -> float | str:
    # The distance between the map points of two places, or empty when one has none.
    point_a = filed_a[["latitude", "longitude"]].dropna()
    point_b = filed_b[["latitude", "longitude"]].dropna()
    if point_a.empty or point_b.empty:
        return ""
    return round(distance_km(tuple(point_a.iloc[0]), tuple(point_b.iloc[0])), 3)


def _houses_under_two_places(df: pd.DataFrame, cache: dict, left_as_filed: tuple[dict, ...]) -> list[list]:
    # Every two places of one confirmed donor's house number in one state, the place filed most first; a pair a
    # person read and left as filed is not listed.
    donor_of_filing = dict(zip(df["sub_id"].astype(str), df["donor_key"], strict=True))
    read = set()
    for row in left_as_filed:
        if row["other_street"]:
            donor, other_zip = donor_of_filing.get(row["anchor_sub_id"], ""), row["other_zip"] or row["zip"]
            read |= {(donor, row["street"], row["zip"], row["other_street"], other_zip)}
            read |= {(donor, row["other_street"], other_zip, row["street"], row["zip"])}
    house = filled_text(df["contributor_street_1"]).map(house_number)
    people = df["identity_status"].eq("confirmed") & filled_text(df["contributor_zip"]).ne("") & house.ne("")
    filings = df[people].assign(key=address_keys(df[people]))
    rows = []
    for (donor, state), own in filings.groupby(["donor_key", "contributor_state"]):
        places = sorted(
            own.groupby(["contributor_street_1", "contributor_zip"]), key=lambda place: (-len(place[1]), place[0])
        )
        for (place_a, filed_a), (place_b, filed_b) in combinations(places, 2):
            if not _one_house_number(place_a[0], place_b[0]) or (donor, *place_a, *place_b) in read:
                continue
            first = filed_a.iloc[0]
            city = filed_a["contributor_city"].mode().iloc[0]
            census_read = _what_the_census_read(cache.get(first["key"], {}))
            place = [first["contributor_street_1"], city, state, first["contributor_zip"], *census_read]
            other = [*place_b, len(filed_b), filed_b["sub_id"].iloc[0], _km_apart(filed_a, filed_b)]
            rows.append(["two_streets", *place, len(filed_a), donor, first["sub_id"], *other])
    return sorted(rows, key=lambda row: (-row[13], row[9]))


def _clean_columns_as_text(df: pd.DataFrame) -> str:
    # geocode.py adds the coordinates only: the columns clean.py wrote must be written back as they were read.
    return df[list(CLEAN_COLUMNS)].to_csv(index=False)


def main() -> None:
    """Read the cleaned data, geocode the addresses not yet in the cache and save."""
    parser = argparse.ArgumentParser(description="Find map points for the cleaned addresses")
    parser.add_argument("--cache-only", action="store_true", help="ask no map service; use the cache alone")
    arguments = parser.parse_args(sys.argv[1:])
    start = time.perf_counter()
    load_env()
    if not CLEANED_CSV.exists():
        logger.error("No cleaned CSV found. Run python clean.py first.")
        sys.exit(1)
    csv_name = CLEANED_CSV.relative_to(PROJECT_ROOT)
    df = read_pipeline_csv(CLEANED_CSV)
    check_input("geocode.py", df.columns)
    cleaned_as_read = _clean_columns_as_text(df)
    logger.info("Reading: %s (%s rows)", csv_name, f"{len(df):,}")

    logger.info("[1/2] Finding contributor coordinates")
    cache = read_geocode_cache()
    address_rules = read_rule_rows("address_rules.csv")
    left_as_filed = tuple(rows_of(address_rules, "left_as_filed"))
    geocode_addresses(df, cache, arguments.cache_only)
    df = apply_coordinates(df, cache)
    write_address_review(df, cache, left_as_filed)
    logger.info("Rows with contributor coordinates: %s / %s", f"{df['latitude'].notna().sum():,}", f"{len(df):,}")

    logger.info("[2/2] Checking data and saving")
    # The coordinates go before employer_status, in the order the loader reads.
    df = df[[column for column in LOADED_COLUMNS if column in df.columns]]
    if _clean_columns_as_text(df) != cleaned_as_read:
        raise ContractError(f"geocode.py changed a column clean.py wrote; {csv_name} was left as it was")
    write_csv_atomic(df, CLEANED_CSV)

    minutes, seconds = divmod(round(time.perf_counter() - start), 60)
    logger.info("Saved: %s", csv_name)
    logger.info("Completed in %dm %02ds.", minutes, seconds)
    logger.info("Next: python loader.py --reset")
