"""US states and territories, the FEC's code for abroad, the geocode cache key of an address, two points' distance."""

import math

import pandas as pd

from fec.common.files import read_rows
from fec.common.settings import REFERENCE_DIR
from fec.common.text import upper_text
from fec.common.words import ordered_words

EARTH_RADIUS_KM = 6371.0

# One table for the states: the database loads its code and name columns, the checks here read the rest.
_STATES = read_rows(REFERENCE_DIR / "us_states.csv")
US_STATES = frozenset(row["code"] for row in _STATES)
US_TERRITORIES = frozenset(row["code"] for row in _STATES if row["territory"])
# Geocoding bounds: (lat_min, lat_max, lng_min, lng_max) per state.
_BOUNDS = ("lat_min", "lat_max", "lng_min", "lng_max")
US_STATE_BBOX = {row["code"]: tuple(float(row[bound]) for bound in _BOUNDS) for row in _STATES}
# The FEC's state code for an address abroad: every foreign filing ends with it, and nothing else does.
FOREIGN_STATE_CODE = ordered_words("foreign_state_code")[0]


def is_abroad(df: pd.DataFrame) -> pd.Series:
    """Mark the filings whose state is the FEC's code for abroad."""
    return upper_text(df["contributor_state"]).eq(FOREIGN_STATE_CODE)


def address_keys(df: pd.DataFrame) -> pd.Series:
    """Return the key the geocode cache uses for each filing: street|city|state|zip."""
    address = df[["contributor_street_1", "contributor_city", "contributor_state", "contributor_zip"]]
    return address.fillna("").astype(str).agg("|".join, axis=1)


def distance_km(first: tuple[float, float], second: tuple[float, float]) -> float:
    """Return the distance in km between two (latitude, longitude) points on the Earth (the haversine formula)."""
    lat1, lng1, lat2, lng2 = (math.radians(value) for value in (*first, *second))
    half = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(half))
