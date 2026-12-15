"""Find map points for the cleaned addresses: cache, the Census batch, then OpenStreetMap and Census one by one.

Run: python geocode.py
     python geocode.py --cache-only   asks no map service: an address the cache lacks stays without a point
                                      (the check on GitHub runs this way)

Steps, in order (main):
    1. read_pipeline_csv       data/output/contributions_cleaned.csv
    2. read_geocode_cache      data/cache/geocode_cache.json: the answer of every earlier lookup, by address
    3. geocode_addresses       check new addresses with the Census batch (check_with_census), then look up one by
                               one what it did not place (providers.py), and save the cache; with --cache-only,
                               count_uncached instead
    4. apply_coordinates       latitude and longitude from the cache; foreign filings stay empty
    5. write_address_review    data/reports/address_review.csv: the addresses no map found; a decision goes to
                               data/rules/address_rules.csv
    6. write_house_spellings   data/reports/house_spellings.csv: one donor's house filed under two streets, with
                               the distance of their points (house_spellings.py); a decision goes to address_rules
    7. write_csv_atomic        save the CSV with the coordinates, once the columns clean.py wrote are found
                               as they were read (_clean_columns_as_text)
"""

import argparse
import json
import sys
import time

import numpy as np
import pandas as pd

from fec.cleaning.addresses.foreign_addresses import foreign_address_mask
from fec.common.columns import CLEAN_COLUMNS, LOADED_COLUMNS, ContractError, check_input, check_output
from fec.common.files import read_pipeline_csv, write_csv_atomic, write_json_atomic
from fec.common.log import get_logger
from fec.common.places import address_keys
from fec.common.settings import ADDRESS_REVIEW_CSV, CLEANED_CSV, GEOCODE_CACHE_JSON, PROJECT_ROOT, load_env
from fec.geocoding.addresses_read import addresses_left_as_filed
from fec.geocoding.coordinate_checks import accepted_coordinates, is_street_address, is_us_state
from fec.geocoding.house_spellings import write_house_spellings
from fec.geocoding.providers import CENSUS_BATCH_SIZE, GeocoderUnavailableError, census, census_batch, nominatim
from fec.rules import filings_abroad, read_rule_rows, rows_of

logger = get_logger(__name__)

SAVE_CACHE_EVERY = 50


def read_geocode_cache() -> dict:
    """Read the cache of every earlier lookup by address "street|city|state|zip", or empty on a first run.

    An entry holds a point (lat, lng, country) and its source, the service or person that placed it; the Census
    batch check (census_check, and census_address when the Census corrected the address); and lookup_status, how
    the last lookup one by one ended (found, not_found, transient_fail). An entry without a point has no source.
    """
    if not GEOCODE_CACHE_JSON.exists():
        return {}
    return json.loads(GEOCODE_CACHE_JSON.read_text(encoding="utf-8"))


def _needs_lookup(key: str, entry: dict | None) -> bool:
    # An address no lookup found is not asked again; one the services could not answer is.
    if accepted_coordinates(key, entry) is not None:
        return False
    return (entry or {}).get("lookup_status") != "not_found"


def _look_up(key: str) -> dict | None:
    street, city, state, zipcode = key.split("|")
    if not is_street_address(street) or not is_us_state(state):
        return None
    unavailable = None
    for provider in (nominatim, census):
        try:
            entry = provider(street, city, state, zipcode)
        except GeocoderUnavailableError as error:
            unavailable = error
            continue
        if entry is not None and accepted_coordinates(key, entry) is not None:
            return entry
    if unavailable is not None:
        raise unavailable
    return None


def _look_up_and_record(key: str, cache: dict) -> str:
    try:
        entry = _look_up(key)
    except GeocoderUnavailableError as error:
        logger.debug("Geocoding unavailable for %s: %s", key, error)
        entry, outcome = None, "transient_fail"
    else:
        outcome = "found" if entry else "not_found"
    # A point an earlier run stored is kept when this lookup finds none.
    cache[key] = {**cache.get(key, {}), **(entry or {}), "lookup_status": outcome}
    return outcome


def _can_have_point(key: str) -> bool:
    street, _, state, _ = key.split("|")
    return is_street_address(street) and is_us_state(state)


def check_with_census(keys: list[str], cache: dict) -> None:
    """Check with the Census batch every address the cache holds no Census check for.

    The answer is kept in the cache entry (census_check, census_address). An address with no accepted point yet,
    one an earlier lookup did not find included, takes the Census point; a point an earlier lookup found is kept.
    """
    unchecked = [key for key in keys if "census_check" not in cache.get(key, {}) and _can_have_point(key)]
    for start in range(0, len(unchecked), CENSUS_BATCH_SIZE):
        batch = unchecked[start : start + CENSUS_BATCH_SIZE]
        try:
            checks = census_batch(batch)
        except GeocoderUnavailableError as error:
            logger.warning("WARNING: Census batch check unavailable (%s); the rest are looked up one by one", error)
            return
        if not checks:
            continue
        for key, check in checks.items():
            _record_census_check(key, check, cache)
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


def write_address_review(
    df: pd.DataFrame, cache: dict, foreign_filings: frozenset[str], left_as_filed: tuple[dict, ...]
) -> None:
    """List the addresses no map found: no lookup found them, or the Census did not find them exactly.

    An address OpenStreetMap or Google placed at its house number exists, even when the Census writes it another
    way (2165 MAYA PALM DR E for 2165 E MAYA PALM DR) or does not know it; it is not listed, nor is an address a
    person read and left as filed (the left_as_filed rows of address_rules.csv).
    """
    keys = address_keys(df)[~foreign_address_mask(df, foreign_filings)]
    filings = keys.value_counts()
    read = addresses_left_as_filed(left_as_filed)
    # A filing of the address and its donors, so that a rule can name them (match_sub_id).
    first_sub_id = df.loc[keys.index, "sub_id"].groupby(keys).first()
    donors = df.loc[keys.index, "donor_key"].groupby(keys).agg(lambda found: " ".join(sorted(set(found))))
    rows = []
    for key in filings.index:
        entry = cache.get(key, {})
        not_found = entry.get("lookup_status") == "not_found"
        census_missed = entry.get("census_check") in ("Non_Exact", "Tie", "No_Match")
        if not (not_found or census_missed) or not _can_have_point(key) or key in read:
            continue
        if accepted_coordinates(key, entry) is not None:
            continue
        rows.append(
            (
                *key.split("|"),
                entry.get("lookup_status", ""),
                entry.get("census_check", ""),
                entry.get("census_address", ""),
                filings[key],
                donors[key],
                first_sub_id[key],
            )
        )
    columns = [
        "street",
        "city",
        "state",
        "zip",
        "lookup_status",
        "census_check",
        "census_address",
        "filings",
        "donor_keys",
        "sub_id",
    ]
    write_csv_atomic(pd.DataFrame(rows, columns=columns), ADDRESS_REVIEW_CSV)
    if rows:
        logger.info("Addresses for review: %s (%s)", f"{len(rows):,}", ADDRESS_REVIEW_CSV.name)


def geocode_addresses(df: pd.DataFrame, cache: dict, foreign_filings: frozenset[str]) -> None:
    """Check new addresses with the Census batch, then look up what it did not place, saving the cache."""
    keys = address_keys(df)[~foreign_address_mask(df, foreign_filings)]
    keys = [key for key in keys.unique() if key != "|||"]
    check_with_census(keys, cache)
    todo = [key for key in keys if _needs_lookup(key, cache.get(key))]
    logger.info(
        "Addresses: %s | cached: %s | remaining: %s", f"{len(keys):,}", f"{len(keys) - len(todo):,}", f"{len(todo):,}"
    )
    if not todo:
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


def count_uncached(df: pd.DataFrame, cache: dict, foreign_filings: frozenset[str]) -> None:
    """Log how many addresses a lookup would ask about; nothing is looked up and the cache is not written."""
    keys = address_keys(df)[~foreign_address_mask(df, foreign_filings)]
    keys = [key for key in keys.unique() if key != "|||"]
    uncached = [key for key in keys if _needs_lookup(key, cache.get(key))]
    logger.info(
        "Addresses: %s | cached: %s | not looked up (--cache-only): %s",
        f"{len(keys):,}",
        f"{len(keys) - len(uncached):,}",
        f"{len(uncached):,}",
    )


def apply_coordinates(df: pd.DataFrame, cache: dict, foreign_filings: frozenset[str]) -> pd.DataFrame:
    """Set latitude and longitude from the accepted cache entries; foreign filings stay empty."""
    keys = address_keys(df)
    latitudes, longitudes = {}, {}
    for key in keys.unique():
        point = accepted_coordinates(key, cache.get(key))
        if point is not None:
            latitudes[key], longitudes[key] = point
    df["latitude"] = keys.map(latitudes).astype(float)
    df["longitude"] = keys.map(longitudes).astype(float)
    df.loc[foreign_address_mask(df, foreign_filings), ["latitude", "longitude"]] = np.nan
    return df


def _read_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Find map points for the cleaned addresses")
    parser.add_argument("--cache-only", action="store_true", help="ask no map service; use the cache alone")
    return parser.parse_args(sys.argv[1:])


def _clean_columns_as_text(df: pd.DataFrame) -> str:
    # geocode.py adds the coordinates only: the columns clean.py wrote must be written back as they were read.
    return df[list(CLEAN_COLUMNS)].to_csv(index=False)


def main() -> None:
    """Read the cleaned data, geocode the addresses not yet in the cache and save."""
    arguments = _read_arguments()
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
    foreign_filings = filings_abroad(address_rules)
    left_as_filed = tuple(rows_of(address_rules, "left_as_filed"))
    if arguments.cache_only:
        count_uncached(df, cache, foreign_filings)
    else:
        geocode_addresses(df, cache, foreign_filings)
    df = apply_coordinates(df, cache, foreign_filings)
    write_address_review(df, cache, foreign_filings, left_as_filed)
    write_house_spellings(df, cache, foreign_filings, left_as_filed)
    logger.info("Rows with contributor coordinates: %s / %s", f"{df['latitude'].notna().sum():,}", f"{len(df):,}")

    logger.info("[2/2] Checking data and saving")
    # The coordinates go before employer_status, in the order the loader reads.
    df = df[[column for column in LOADED_COLUMNS if column in df.columns]]
    check_output("geocode.py", df.columns, LOADED_COLUMNS)
    if _clean_columns_as_text(df) != cleaned_as_read:
        raise ContractError(f"geocode.py changed a column clean.py wrote; {csv_name} was left as it was")
    write_csv_atomic(df, CLEANED_CSV)

    minutes, seconds = divmod(round(time.perf_counter() - start), 60)
    logger.info("Saved: %s", csv_name)
    logger.info("Completed in %dm %02ds.", minutes, seconds)
    logger.info("Next: python loader.py --reset")
