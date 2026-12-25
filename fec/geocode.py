"""Find map points: cache, Census batch, then OpenStreetMap."""

import argparse
import logging
import time

import pandas as pd

from fec.geocoding import map_points, review, services
from fec.matching import keys
from fec.shared import files, filing_columns, paths, rules, runs

logger = logging.getLogger(__name__)

_CENSUS_SOURCE = "census"
_CENSUS_BATCH_SIZE = 2_000
_SAVE_CACHE_EVERY = 50
# An office's address in the order of map_points.KEY_COLUMNS.
_OFFICE_KEY_COLUMNS = ("street_1", "city", "state_code", "zip_code")


# Geocode the addresses not in the cache and save.
def main() -> None:
    runs.set_up_logging()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-only", action="store_true", help="ask no map service; use the cache alone")
    args = parser.parse_args()
    start = time.perf_counter()
    runs.read_env_file()
    with runs.stop_on(ValueError):
        runs.check_file(paths.CLEANED_FILINGS, written_by="clean.py")
        df = files.read_text_csv(paths.CLEANED_FILINGS)
        runs.check_columns(paths.CLEANED_FILINGS, df.columns, filing_columns.CLEANED_COLUMNS)
        address_rules = rules.read_rule_rows(paths.ADDRESS_RULES)
        held_keys = keys.find_held_keys(rules.read_rule_rows(paths.IDENTITY_RULES))
    logger.info("Reading: %s (%s rows)", runs.show_path(paths.CLEANED_FILINGS), f"{len(df):,}")

    logger.info("[1/2] Finding the map points")
    cache = map_points.read_geocode_cache()
    left_as_filed = rules.select_action_rows(address_rules, "left_as_filed")
    offices = files.read_text_csv(paths.CLEANED_OFFICES)
    df["_address_key"] = map_points.make_address_keys(df)
    office_keys = map_points.make_address_keys(offices, _OFFICE_KEY_COLUMNS)
    reference_points = read_reference_points(offices, office_keys)
    unplaced_offices = set(office_keys) - reference_points.keys()
    _geocode_addresses(sorted(set(df["_address_key"]) | unplaced_offices), cache, args.cache_only)
    points = choose_points(set(df["_address_key"]) | set(office_keys), cache, reference_points)
    set_points(df, df["_address_key"], points)
    set_points(offices, office_keys, points)
    review.write_address_review(df, cache, left_as_filed, held_keys)
    review.fill_proposal_distances(df)
    for what, frame in (("Filings with a map point", df), ("Company offices with a map point", offices)):
        logger.info("%s: %s / %s", what, f"{frame['latitude'].notna().sum():,}", f"{len(frame):,}")

    logger.info("[2/2] Saving")
    files.write_csv_atomic(paths.CLEANED_FILINGS, df[list(filing_columns.LOADED_COLUMNS)])
    files.write_csv_atomic(paths.CLEANED_OFFICES, offices[list(filing_columns.OFFICE_COLUMNS)])
    logger.info("Saved: %s", runs.show_path(paths.CLEANED_FILINGS))
    logger.info("Completed in %s. Next: python loader.py --reset", runs.get_elapsed_text(start))


# Return each address's first point in the company file.
def read_reference_points(offices: pd.DataFrame, office_keys: pd.Series) -> dict[str, tuple[float, float]]:
    points = {}
    for key, latitude, longitude in zip(office_keys, offices["latitude"], offices["longitude"], strict=True):
        if latitude:
            points.setdefault(key, (float(latitude), float(longitude)))
    return points


# Look up new addresses: Census first, then OpenStreetMap.
def _geocode_addresses(filed_keys: list[str], cache: dict[str, dict], cache_only: bool) -> None:
    address_keys = [key for key in filed_keys if map_points.can_have_point(key)]
    if not cache_only:
        _ask_census(address_keys, cache)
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
            if done % _SAVE_CACHE_EVERY == 0:
                files.write_json_atomic(paths.GEOCODE_CACHE, cache)
                logger.info("[%s/%s] " + outcomes, done, len(todo), *counts.values())
    finally:
        files.write_json_atomic(paths.GEOCODE_CACHE, cache)
    logger.info("Lookups finished: %s | " + outcomes, len(todo), *counts.values())


# Ask the Census batch about every unchecked address.
def _ask_census(address_keys: list[str], cache: dict[str, dict]) -> None:
    unchecked = [key for key in address_keys if "census_check" not in cache.get(key, {})]
    for start in range(0, len(unchecked), _CENSUS_BATCH_SIZE):
        batch = unchecked[start : start + _CENSUS_BATCH_SIZE]
        try:
            checks = services.ask_census_batch(batch)
        except services.GeocoderUnavailableError as error:
            logger.warning("Census batch check unavailable (%s); the rest are looked up one by one", error)
            return
        for key, check in checks.items():
            _record_census_check(key, check, cache)
        if checks:
            files.write_json_atomic(paths.GEOCODE_CACHE, cache)
        logger.info("Census batch check: %s of %s addresses", f"{start + len(batch):,}", f"{len(unchecked):,}")


# Record one Census answer in the cache.
def _record_census_check(key: str, check: dict, cache: dict[str, dict]) -> None:
    entry = cache.setdefault(key, {})
    point = {"lat": check.get("lat"), "lng": check.get("lng"), "source": _CENSUS_SOURCE}
    if (
        map_points.get_accepted_coordinates(key, entry) is None
        and map_points.get_accepted_coordinates(key, point) is not None
    ):
        entry.update(point)
    entry["census_check"] = check["census_check"]
    if check["census_check"] == "Non_Exact":
        entry["census_address"] = check["census_address"]


# Say whether an address must be looked up.
def _needs_lookup(key: str, entry: dict | None) -> bool:
    return map_points.get_accepted_coordinates(key, entry) is None and (entry or {}).get("lookup_status") != "not_found"


# Look up one address in OpenStreetMap and record it.
def _look_up_and_record(key: str, cache: dict[str, dict]) -> str:
    try:
        entry = services.ask_nominatim(key)
    except services.GeocoderUnavailableError as error:
        logger.debug("Geocoding unavailable for %s: %s", key, error)
        entry, outcome = None, "transient_fail"
    else:
        entry = entry if map_points.get_accepted_coordinates(key, entry) is not None else None
        outcome = "found" if entry else "not_found"
    recorded = cache.setdefault(key, {})
    recorded.update(entry or {})
    recorded["lookup_status"] = outcome
    return outcome


# Return each address's point: the maps', else the company file's.
def choose_points(
    address_keys: set[str], cache: dict[str, dict], reference_points: dict[str, tuple[float, float]]
) -> dict[str, tuple[float, float]]:
    points = {}
    for key in address_keys:
        point = map_points.get_accepted_coordinates(key, cache.get(key)) or reference_points.get(key)
        if point:
            points[key] = point
    return points


# Write each row's latitude and longitude.
def set_points(df: pd.DataFrame, address_keys: pd.Series, points: dict[str, tuple[float, float]]) -> None:
    for position, column in enumerate(filing_columns.POINT_COLUMNS):
        df[column] = address_keys.map({key: point[position] for key, point in points.items()}).astype(float)
