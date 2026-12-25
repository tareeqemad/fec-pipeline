"""Read the map point cache and the points it accepts."""

import json
import math
import re

import pandas as pd

from fec.shared import files, paths, word_lists

# A PO box or punctuation before a number: no house.
_NO_HOUSE_RE = re.compile(r"^(?:P ?O ?BOX\b|[^A-Z0-9\s]+\d)")
# A cache key: the address without its unit.
KEY_COLUMNS = ("contributor_street_1", "contributor_city", "contributor_state", "contributor_zip")
_EARTH_RADIUS_KM = 6371.0
# Geocoding bounds: (lat_min, lat_max, lng_min, lng_max) per state.
_BOUNDS = ("lat_min", "lat_max", "lng_min", "lng_max")
_STATE_BOUNDS = {row["code"]: tuple(float(row[bound]) for bound in _BOUNDS) for row in files.read_rows(paths.STATES)}


# Read the cache of earlier lookups by address.
def read_geocode_cache() -> dict[str, dict]:
    if not paths.GEOCODE_CACHE.exists():
        return {}
    return json.loads(paths.GEOCODE_CACHE.read_text(encoding="utf-8"))


# Return a cache entry's point when it passes the checks.
def get_accepted_coordinates(key: str, entry: dict | None) -> tuple[float, float] | None:
    if not entry or entry.get("lat") is None or entry.get("lng") is None:
        return None
    if not can_have_point(key):
        return None
    state = split_address_key(key)[2]
    lat, lng = float(entry["lat"]), float(entry["lng"])
    south, north, west, east = _STATE_BOUNDS[state]
    return (lat, lng) if south - 1 <= lat <= north + 1 and west - 1 <= lng <= east + 1 else None


# Say whether a map can place this cache key.
def can_have_point(key: str) -> bool:
    street, _, state, _ = split_address_key(key)
    is_street = bool(street) and not street.isdigit() and not _NO_HOUSE_RE.match(street)
    return is_street and state in word_lists.US_STATES


# Return the street, city, state and ZIP of a key.
def split_address_key(key: str) -> tuple[str, str, str, str]:
    street, city, state, zipcode = key.split("|")
    return street, city, state, zipcode


# Return each row's address as one key.
def make_address_keys(df: pd.DataFrame, columns: tuple[str, ...] = KEY_COLUMNS) -> pd.Series:
    first, *rest = (df[column] for column in columns)
    return first.str.cat(rest, sep="|")


# Return the distance in km between two points.
def measure_distance_km(first: tuple[float, float], second: tuple[float, float]) -> float:
    lat1, lng1, lat2, lng2 = (math.radians(value) for value in (*first, *second))
    half = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * _EARTH_RADIUS_KM * math.asin(math.sqrt(half))
