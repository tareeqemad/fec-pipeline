"""Find map points: cache, Census batch, then OpenStreetMap."""

import argparse
import csv
import io
import json
import re
import time
from functools import cache
from itertools import combinations

import pandas as pd
import requests

from fec import common, paths, rules
from fec.clean import addresses
from fec.match import keys

logger = common.get_logger(__name__)

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
NOMINATIM_USER_AGENT = "FEC-Geocoder/1.0 (research project)"
NOMINATIM_SECONDS_BETWEEN_REQUESTS = 15.0  # the public server's rule
OTHER_NOMINATIM_SECONDS_BETWEEN_REQUESTS = 1.0  # a server of your own
NOMINATIM_SOURCE = "nominatim"
CENSUS_SOURCE = "census"
CENSUS_BATCH_URL = "https://geocoding.geo.census.gov/geocoder/locations/addressbatch"
CENSUS_BATCH_SIZE = 2_000
CENSUS_BATCH_TIMEOUT = 300
CENSUS_RETRY_SECONDS = 1.0
TIMEOUT = 10
RETRIES = 2

_AREA_TYPES = common.get_words("nominatim_area_types")
_AREA_CATEGORIES = common.get_words("nominatim_area_categories")
_PLACE_CATEGORIES = common.get_words("nominatim_place_categories")
_HOUSE_TYPES = common.get_words("nominatim_house_types")
_HOUSE_ADDRESS_TYPES = common.get_words("nominatim_house_address_types")
STREET_LEVEL_SOURCES = common.get_words("street_level_geocode_sources")
# A PO box or punctuation before a number: no house.
_NO_HOUSE_RE = re.compile(r"^(?:P ?O ?BOX\b|[^A-Z0-9\s]+\d)")
# The digits, spaces and hyphens a street starts with.
_LEADING_NUMBER_RE = re.compile(r"[\d\s-]*")
_NOT_A_DIGIT_RE = re.compile(r"\D")
_last_nominatim_request = float("-inf")

SAVE_CACHE_EVERY = 50
CENSUS_MISSES = ("Non_Exact", "Tie", "No_Match")
REVIEW_PLACE = ["reason", "street", "city", "state", "zip", "lookup_status", "census_check", "census_address"]
REVIEW_FILINGS = ["filings", "donor_keys", "sub_id", "other_street", "other_zip", "other_filings", "other_sub_id"]
REVIEW_COLUMNS = [*REVIEW_PLACE, *REVIEW_FILINGS, "km_apart"]


class GeocoderUnavailableError(RuntimeError):
    """A service failed temporarily; this is not an address miss."""


def main() -> None:
    """Geocode the addresses not in the cache and save."""
    parser = argparse.ArgumentParser(description="Find map points for the cleaned addresses")
    parser.add_argument("--cache-only", action="store_true", help="ask no map service; use the cache alone")
    arguments = parser.parse_args()
    start = time.perf_counter()
    common.load_env()
    if not paths.CLEANED_FILINGS.exists():
        logger.error("No cleaned CSV found. Run python clean.py first.")
        raise SystemExit(1)
    csv_name = paths.CLEANED_FILINGS.relative_to(paths.PROJECT_ROOT)
    df = common.read_text_csv(paths.CLEANED_FILINGS)
    common.check_input("geocode.py", df.columns)
    logger.info("Reading: %s (%s rows)", csv_name, f"{len(df):,}")

    logger.info("[1/2] Finding contributor coordinates")
    cache = read_geocode_cache()
    try:
        address_rules = rules.read_rule_rows(paths.ADDRESS_RULES)
        held_keys = keys.find_held_keys(keys.build_identity_rules(rules.read_rule_rows(paths.IDENTITY_RULES)))
    except ValueError as error:
        logger.error("%s", error)
        raise SystemExit(1) from error
    left_as_filed = tuple(common.select_action_rows(address_rules, "left_as_filed"))
    address_keys = common.make_address_keys(df)
    geocode_addresses(address_keys[~common.is_abroad(df)], cache, arguments.cache_only)
    apply_coordinates(df, address_keys, cache)
    write_address_review(df, address_keys, cache, left_as_filed, held_keys)
    logger.info("Rows with contributor coordinates: %s / %s", f"{df['latitude'].notna().sum():,}", f"{len(df):,}")

    logger.info("[2/2] Saving")
    common.write_csv_atomic(df[list(common.LOADED_COLUMNS)], paths.CLEANED_FILINGS)

    minutes, seconds = divmod(round(time.perf_counter() - start), 60)
    logger.info("Saved: %s", csv_name)
    logger.info("Completed in %dm %02ds.", minutes, seconds)
    logger.info("Next: python loader.py --reset")


def read_geocode_cache() -> dict:
    """Read the cache of earlier lookups by address."""
    if not paths.GEOCODE_CACHE.exists():
        return {}
    return json.loads(paths.GEOCODE_CACHE.read_text(encoding="utf-8"))


def geocode_addresses(home_keys: pd.Series, cache: dict, cache_only: bool) -> None:
    """Look up new addresses: Census first, then OpenStreetMap."""
    address_keys = [key for key in home_keys.unique() if can_have_point(key)]
    if not cache_only:
        check_with_census(address_keys, cache)
    todo = [key for key in address_keys if _needs_lookup(key, cache.get(key))]
    remaining = "not looked up (--cache-only)" if cache_only else "remaining"
    logger.info(
        "Addresses: %s | cached: %s | %s: %s",
        f"{len(address_keys):,}",
        f"{len(address_keys) - len(todo):,}",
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
                common.write_json_atomic(paths.GEOCODE_CACHE, cache, ensure_ascii=False)
                logger.info("[%s/%s] " + outcomes, done, len(todo), *counts.values())
    finally:
        common.write_json_atomic(paths.GEOCODE_CACHE, cache, ensure_ascii=False)
    logger.info("Lookups finished: %s | " + outcomes, len(todo), *counts.values())


def can_have_point(key: str) -> bool:
    """Say whether a map can place this cache key."""
    street, _, state, _ = key.split("|")
    is_street = bool(street) and not street.isdigit() and not _NO_HOUSE_RE.match(street)
    return is_street and state in common.US_STATES


def check_with_census(address_keys: list[str], cache: dict) -> None:
    """Check with the Census batch every unchecked address."""
    unchecked = [key for key in address_keys if "census_check" not in cache.get(key, {})]
    for start in range(0, len(unchecked), CENSUS_BATCH_SIZE):
        batch = unchecked[start : start + CENSUS_BATCH_SIZE]
        try:
            checks = ask_census_batch(batch)
        except GeocoderUnavailableError as error:
            logger.warning("Census batch check unavailable (%s); the rest are looked up one by one", error)
            return
        for key, check in checks.items():
            _record_census_check(key, check, cache)
        if checks:
            common.write_json_atomic(paths.GEOCODE_CACHE, cache, ensure_ascii=False)
        logger.info("Census batch check: %s of %s addresses", f"{start + len(batch):,}", f"{len(unchecked):,}")


def ask_census_batch(address_keys: list[str]) -> dict[str, dict]:
    """Check addresses in one Census batch request."""
    lines = io.StringIO()
    writer = csv.writer(lines)
    for number, key in enumerate(address_keys):
        writer.writerow([number, *key.split("|")])
    files = {"addressFile": ("addresses.csv", lines.getvalue(), "text/csv")}
    data = {"benchmark": "Public_AR_Current"}
    response = _send_request(
        "Census batch", "POST", CENSUS_BATCH_URL, CENSUS_BATCH_TIMEOUT, CENSUS_RETRY_SECONDS, files=files, data=data
    )
    results = {}
    for row in csv.reader(io.StringIO(response.text)):
        if len(row) >= 3 and row[0].isdigit():
            key = address_keys[int(row[0])]
            results[key] = _read_census_batch_row(row, key)
    return results


def _send_request(
    service: str, method: str, url: str, timeout: float, retry_wait: float, **request: object
) -> requests.Response:
    """Send a request, asking a busy service again twice."""
    last_error = f"{service} unavailable"
    for attempt in range(1 + RETRIES):
        try:
            response = requests.request(method, url, timeout=timeout, **request)
            if response.ok:
                return response
            last_error = f"{service} HTTP {response.status_code}"
            if response.status_code != 429 and response.status_code < 500:
                raise GeocoderUnavailableError(last_error)
        except requests.exceptions.RequestException as error:
            last_error = f"{service} {type(error).__name__}"
        if attempt < RETRIES:
            time.sleep(retry_wait * 2**attempt)
    raise GeocoderUnavailableError(last_error)


def _read_census_batch_row(row: list[str], key: str) -> dict:
    """Read one row of a Census batch answer."""
    if row[2] != "Match":
        return {"census_check": row[2]}
    check = {"census_check": row[3], "census_address": row[4]}
    street, _, state, zipcode = key.split("|")
    matched = [part.strip() for part in row[4].split(",")]
    number = matched[0].split()[0] if matched[0] else ""
    matched_state, matched_zip = (matched[-2], matched[-1]) if len(matched) >= 4 else ("", "")
    if _is_same_house(street, state, zipcode, (number, matched_state, matched_zip)):
        longitude, latitude = row[5].split(",")
        check["lat"] = float(latitude)
        check["lng"] = float(longitude)
    return check


def _is_same_house(street: str, state: str, zipcode: str, found: tuple[object, object, object]) -> bool:
    """Say whether an answer names the house asked."""
    number, found_state, found_zip = (str(part or "").strip().upper() for part in found)
    expected = addresses.get_house_number(street)
    if expected:
        same_number = expected == number
    else:
        first_word = street.split(maxsplit=1)[0] if street else ""
        same_number = not any(char.isdigit() for char in first_word) or first_word == number
    same_state = not (state and found_state) or found_state.removeprefix("US-") == state
    same_zip = not (zipcode and found_zip) or found_zip[:5] == zipcode
    return same_number and same_state and same_zip


def _record_census_check(key: str, check: dict, cache: dict) -> None:
    """Record one Census answer in the cache."""
    entry = dict(cache.get(key) or {})
    point = {"lat": check.get("lat"), "lng": check.get("lng"), "source": CENSUS_SOURCE, "country": "US"}
    if get_accepted_coordinates(key, entry) is None and get_accepted_coordinates(key, point) is not None:
        entry.update(point)
    entry["census_check"] = check["census_check"]
    if check["census_check"] == "Non_Exact":
        entry["census_address"] = check["census_address"]
    cache[key] = entry


def get_accepted_coordinates(key: str, entry: dict | None) -> tuple[float, float] | None:
    """Return a cache entry's point when it passes the checks."""
    if not entry or entry.get("lat") is None or entry.get("lng") is None:
        return None
    if entry.get("source") not in STREET_LEVEL_SOURCES or not can_have_point(key):
        return None
    state = key.split("|")[2]
    lat, lng = float(entry["lat"]), float(entry["lng"])
    country = (entry.get("country") or "US").upper()
    south, north, west, east = common.US_STATE_BBOX[state]
    in_state = south - 1 <= lat <= north + 1 and west - 1 <= lng <= east + 1
    in_us = country == "US" or (state in common.US_TERRITORIES and country == state)
    return (lat, lng) if in_us and in_state else None


def _needs_lookup(key: str, entry: dict | None) -> bool:
    """Say whether an address must be looked up."""
    if get_accepted_coordinates(key, entry) is not None:
        return False
    return (entry or {}).get("lookup_status") != "not_found"


def _look_up_and_record(key: str, cache: dict) -> str:
    """Look up one address in OpenStreetMap and record it."""
    street, city, state, zipcode = key.split("|")
    try:
        entry = ask_nominatim(street, city, state, zipcode)
    except GeocoderUnavailableError as error:
        logger.debug("Geocoding unavailable for %s: %s", key, error)
        entry, outcome = None, "transient_fail"
    else:
        entry = entry if get_accepted_coordinates(key, entry) is not None else None
        outcome = "found" if entry else "not_found"
    cache[key] = {**cache.get(key, {}), **(entry or {}), "lookup_status": outcome}
    return outcome


def ask_nominatim(street: str, city: str, state: str, zipcode: str) -> dict | None:
    """Look up a US address in OpenStreetMap, at its pace."""
    global _last_nominatim_request
    params = {
        "q": ", ".join(part for part in (street, city, state, zipcode) if part),
        "format": "jsonv2",
        "limit": 1,
        "addressdetails": 1,
        "countrycodes": f"us,{state.lower()}" if state in common.US_TERRITORIES else "us",
    }
    url, user_agent, delay = read_nominatim_settings()
    wait = delay - (time.monotonic() - _last_nominatim_request)
    if wait > 0:
        time.sleep(wait)
    try:
        response = _send_request(
            "Nominatim", "GET", url, TIMEOUT, delay, params=params, headers={"User-Agent": user_agent}
        )
    finally:
        _last_nominatim_request = time.monotonic()
    try:
        return _read_nominatim_answer(response.json(), street, state, zipcode)
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise GeocoderUnavailableError("Invalid Nominatim response") from error


@cache
def read_nominatim_settings() -> tuple[str, str, float]:
    """Return the Nominatim URL, user agent and wait, read once."""
    url = common.get_env("NOMINATIM_URL", NOMINATIM_URL)
    public = "nominatim.openstreetmap.org" in url
    least = NOMINATIM_SECONDS_BETWEEN_REQUESTS if public else OTHER_NOMINATIM_SECONDS_BETWEEN_REQUESTS
    delay = max(least, float(common.get_env("NOMINATIM_DELAY_SECONDS", least)))
    return url, common.get_env("NOMINATIM_USER_AGENT", NOMINATIM_USER_AGENT), delay


def _read_nominatim_answer(results: list, street: str, state: str, zipcode: str) -> dict | None:
    """Return the point of a Nominatim answer, or None."""
    if not isinstance(results, list):
        raise ValueError("expected a result list")
    if not results:
        return None
    result = results[0]
    address = result.get("address") or {}
    number = str(address.get("house_number") or "")
    if not _is_nominatim_house(result, number):
        return None
    found = (number, address.get("ISO3166-2-lvl4") or address.get("state_code"), address.get("postcode"))
    if not _is_same_house(street, state, zipcode, found):
        return None
    country = str(address.get("country_code") or "").upper() or None
    return {"lat": float(result["lat"]), "lng": float(result["lon"]), "source": NOMINATIM_SOURCE, "country": country}


def _is_nominatim_house(result: dict, number: str) -> bool:
    """Reject area matches even when they carry house numbers."""
    category = result.get("category", result.get("class", ""))
    kind = result.get("type", "")
    address_type = result.get("addresstype", "")
    if category in _AREA_CATEGORIES or address_type in _AREA_TYPES or (kind in _AREA_TYPES and category != "building"):
        return False
    return bool(number) or category in _PLACE_CATEGORIES or kind in _HOUSE_TYPES or address_type in _HOUSE_ADDRESS_TYPES


def apply_coordinates(df: pd.DataFrame, address_keys: pd.Series, cache: dict) -> None:
    """Set latitude and longitude from accepted cache entries."""
    latitudes, longitudes = {}, {}
    for key in address_keys.unique():
        point = get_accepted_coordinates(key, cache.get(key))
        if point is not None:
            latitudes[key], longitudes[key] = point
    df["latitude"] = address_keys.map(latitudes).astype(float)
    df["longitude"] = address_keys.map(longitudes).astype(float)


def write_address_review(
    df: pd.DataFrame, address_keys: pd.Series, cache: dict, left_as_filed: tuple[dict, ...], held_keys: set[str]
) -> None:
    """Write the addresses a person must read."""
    confirmed = ~df["donor_key"].isin(held_keys)
    rows = [
        *_find_addresses_no_map_found(df, address_keys, cache, left_as_filed),
        *_find_houses_under_two_places(df[confirmed], address_keys[confirmed], cache, left_as_filed),
    ]
    blank = dict.fromkeys(REVIEW_COLUMNS, "")
    common.write_csv_atomic(
        pd.DataFrame([blank | row for row in rows], columns=REVIEW_COLUMNS), paths.ADDRESS_REVIEW_REPORT
    )
    if rows:
        logger.info("Addresses for review: %s (%s)", f"{len(rows):,}", paths.ADDRESS_REVIEW_REPORT.name)


def _find_addresses_no_map_found(
    df: pd.DataFrame, address_keys: pd.Series, cache: dict, left_as_filed: tuple[dict, ...]
) -> list[dict]:
    """List the addresses no map service placed."""
    address_keys = address_keys[~common.is_abroad(df)]
    filings = address_keys.value_counts()
    read = {common.join_address_key(row["street"], row["city"], row["state"], row["zip"]) for row in left_as_filed}
    first_sub_id = df.loc[address_keys.index, "sub_id"].groupby(address_keys).first()
    donors_at = df.loc[address_keys.index, "donor_key"].groupby(address_keys)
    donors = donors_at.agg(lambda found: " ".join(sorted(set(found))))
    rows = []
    for key in filings.index:
        entry = cache.get(key, {})
        missed = entry.get("lookup_status") == "not_found" or entry.get("census_check") in CENSUS_MISSES
        if missed and can_have_point(key) and key not in read and get_accepted_coordinates(key, entry) is None:
            place = dict(zip(("street", "city", "state", "zip"), key.split("|"), strict=True))
            found_by = {"filings": filings[key], "donor_keys": donors[key], "sub_id": first_sub_id[key]}
            rows.append({"reason": "no_map", **place, **_get_census_result(entry), **found_by})
    return rows


def _get_census_result(entry: dict) -> dict:
    """Return the lookup status and Census check of an entry."""
    return {column: entry.get(column, "") for column in ("lookup_status", "census_check", "census_address")}


def _reviewed_house_pairs(df: pd.DataFrame, left_as_filed: tuple[dict, ...]) -> set:
    """Index reviewed house pairs regardless of filing order."""
    donor_of_filing = common.map_donor_keys(df)
    read = set()
    for row in left_as_filed:
        if row["other_street"]:
            donor, other_zip = donor_of_filing.get(row["anchor_sub_id"], ""), row["other_zip"] or row["zip"]
            pair = frozenset(((row["street"], row["zip"]), (row["other_street"], other_zip)))
            read.add((donor, pair))
    return read


def _find_houses_under_two_places(
    df: pd.DataFrame, address_keys: pd.Series, cache: dict, left_as_filed: tuple[dict, ...]
) -> list[dict]:
    """List one donor's house filed under two places."""
    read = _reviewed_house_pairs(df, left_as_filed)
    house = common.fill_text(df["contributor_street_1"]).map(addresses.get_house_number)
    has_house = common.fill_text(df["contributor_zip"]).ne("") & house.ne("")
    filings = df[has_house].assign(key=address_keys[has_house])
    by_state = ["donor_key", "contributor_state"]
    places_per_donor = filings.groupby(by_state)[["contributor_street_1", "contributor_zip"]].transform("nunique")
    multiple = filings[places_per_donor.gt(1).any(axis=1)]
    rows = []
    for (donor, state), own in multiple.groupby(by_state):
        places = list(own.groupby(["contributor_street_1", "contributor_zip"]))
        places.sort(key=lambda place: (-len(place[1]), place[0]))
        for (place_a, filed_a), (place_b, filed_b) in combinations(places, 2):
            if not _is_one_house_number(place_a[0], place_b[0]) or (donor, frozenset((place_a, place_b))) in read:
                continue
            first = filed_a.iloc[0]
            rows.append(
                {
                    "reason": "two_streets",
                    "street": first["contributor_street_1"],
                    "city": filed_a["contributor_city"].mode().iloc[0],
                    "state": state,
                    "zip": first["contributor_zip"],
                    **_get_census_result(cache.get(first["key"], {})),
                    "filings": len(filed_a),
                    "donor_keys": donor,
                    "sub_id": first["sub_id"],
                    "other_street": place_b[0],
                    "other_zip": place_b[1],
                    "other_filings": len(filed_b),
                    "other_sub_id": filed_b["sub_id"].iloc[0],
                    "km_apart": _measure_km_apart(filed_a, filed_b),
                }
            )
    return sorted(rows, key=lambda row: (-row["other_filings"], row["donor_keys"]))


def _is_one_house_number(street_a: str, street_b: str) -> bool:
    """Say whether two streets are filed at one number."""
    numbers = (addresses.get_house_number(street_a), addresses.get_house_number(street_b))
    digits = [_NOT_A_DIGIT_RE.sub("", _LEADING_NUMBER_RE.match(street).group()) for street in (street_a, street_b)]
    return all(numbers) and (numbers[0] == numbers[1] or digits[0] == digits[1])


def _measure_km_apart(filed_a: pd.DataFrame, filed_b: pd.DataFrame) -> float | str:
    """Return the distance between two places' map points."""
    point_a = filed_a[["latitude", "longitude"]].dropna()
    point_b = filed_b[["latitude", "longitude"]].dropna()
    if point_a.empty or point_b.empty:
        return ""
    return round(common.measure_distance_km(tuple(point_a.iloc[0]), tuple(point_b.iloc[0])), 3)
