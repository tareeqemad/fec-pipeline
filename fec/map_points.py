"""Read the map point cache and the points it accepts."""

import json
import re

from fec import common, paths

STREET_LEVEL_SOURCES = common.get_words("street_level_geocode_sources")
# A PO box or punctuation before a number: no house.
_NO_HOUSE_RE = re.compile(r"^(?:P ?O ?BOX\b|[^A-Z0-9\s]+\d)")


def read_geocode_cache() -> dict:
    """Read the cache of earlier lookups by address."""
    if not paths.GEOCODE_CACHE.exists():
        return {}
    return json.loads(paths.GEOCODE_CACHE.read_text(encoding="utf-8"))


def get_accepted_coordinates(key: str, entry: dict | None) -> tuple[float, float] | None:
    """Return a cache entry's point when it passes the checks."""
    if not entry or entry.get("lat") is None or entry.get("lng") is None:
        return None
    if entry.get("source") not in STREET_LEVEL_SOURCES or not can_have_point(key):
        return None
    state = common.split_address_key(key)[2]
    lat, lng = float(entry["lat"]), float(entry["lng"])
    country = (entry.get("country") or "US").upper()
    south, north, west, east = common.US_STATE_BBOX[state]
    in_state = south - 1 <= lat <= north + 1 and west - 1 <= lng <= east + 1
    in_us = country == "US" or (state in common.US_TERRITORIES and country == state)
    return (lat, lng) if in_us and in_state else None


def can_have_point(key: str) -> bool:
    """Say whether a map can place this cache key."""
    street, _, state, _ = common.split_address_key(key)
    is_street = bool(street) and not street.isdigit() and not _NO_HOUSE_RE.match(street)
    return is_street and state in common.US_STATES
