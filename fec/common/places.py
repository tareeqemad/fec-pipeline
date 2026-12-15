"""The geocode cache key of an address and the distance between two map points."""

import math

import pandas as pd

EARTH_RADIUS_KM = 6371.0


def address_keys(df: pd.DataFrame) -> pd.Series:
    """Return the key the geocode cache uses for each filing: street|city|state|zip."""
    address = df[["contributor_street_1", "contributor_city", "contributor_state", "contributor_zip"]]
    return address.fillna("").astype(str).agg("|".join, axis=1)


def distance_km(first: tuple[float, float], second: tuple[float, float]) -> float:
    """Return the distance in km between two (latitude, longitude) points on the Earth (the haversine formula)."""
    lat1, lng1, lat2, lng2 = (math.radians(value) for value in (*first, *second))
    half = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(half))
