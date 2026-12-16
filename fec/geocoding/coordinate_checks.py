"""Decide which addresses can be looked up and which coordinates are accepted."""

import re

from fec.common.places import US_STATE_BBOX, US_STATES, US_TERRITORIES
from fec.common.words import words

# Cache sources that place a point at the street address itself.
STREET_LEVEL_SOURCES = words("street_level_geocode_sources")


def is_street_address(street: str) -> bool:
    """Return whether the street can have a map point: not empty, not a PO box, a clear house number.

    A house number alone (2655) names no street, so no map can place it: a lookup would return some other
    street's house with that number.
    """
    street = street.strip()
    is_po_box = re.match(r"^P[.\s]*O[.\s]*BOX\b", street, re.IGNORECASE)
    starts_with_punctuation = re.match(r"^[^A-Z0-9\s]+\d", street, re.IGNORECASE)
    return bool(street) and not street.isdigit() and not is_po_box and not starts_with_punctuation


def is_us_state(state: str) -> bool:
    """Return whether the state is a US state or territory: an address abroad gets no map point."""
    return state.strip().upper() in US_STATES


def can_have_point(key: str) -> bool:
    """Return whether the address of a cache key (street|city|state|zip) is a US street a map can place."""
    street, _, state, _ = key.split("|")
    return is_street_address(street) and is_us_state(state)


def _is_within_state(lat: float, lng: float, state: str) -> bool:
    # One degree of margin around the state's bounding box.
    south, north, west, east = US_STATE_BBOX[state]
    return south - 1 <= lat <= north + 1 and west - 1 <= lng <= east + 1


def accepted_coordinates(key: str, entry: dict | None) -> tuple[float, float] | None:
    """Return the (lat, lng) of a cache entry, or None when the address or the point fails a check."""
    if not entry or entry.get("lat") is None or entry.get("lng") is None:
        return None
    if entry.get("source") not in STREET_LEVEL_SOURCES or key.count("|") != 3:
        return None
    street, _, state, _ = key.split("|")
    if not is_street_address(street) or not is_us_state(state):
        return None
    lat, lng = float(entry["lat"]), float(entry["lng"])
    state = state.strip().upper()
    country = (entry.get("country") or "US").upper()
    in_us = country == "US" or (state in US_TERRITORIES and country == state)
    return (lat, lng) if in_us and _is_within_state(lat, lng, state) else None
