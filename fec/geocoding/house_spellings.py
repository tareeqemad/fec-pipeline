"""List the houses one donor files under two streets, with what the filings and the map say, for a person to read.

align_houses (fec/cleaning/addresses/donor_addresses.py) joins only the spellings that read the same. Any other two
streets at one house number of one donor, in one ZIP, are a slip (2373 BRODWAY), a cut text, a corner house with
two streets, or a move. A person decides from the filings and the distance between the two map points; a decision
is a row of data/rules/address_rules.csv.
"""

import math
from itertools import combinations

import pandas as pd

from fec.cleaning.addresses.donor_addresses import house_number
from fec.cleaning.addresses.foreign_addresses import foreign_address_mask
from fec.common.files import write_csv_atomic
from fec.common.log import get_logger
from fec.common.settings import REPORTS_DIR

logger = get_logger(__name__)

HOUSE_SPELLINGS_CSV = REPORTS_DIR / "house_spellings.csv"
EARTH_RADIUS_KM = 6371.0
COLUMNS = [
    "donor_key",
    "contributor_name",
    "zip",
    "house",
    "street_a",
    "city_a",
    "filings_a",
    "first_a",
    "last_a",
    "street_b",
    "city_b",
    "filings_b",
    "first_b",
    "last_b",
    "same_month",
    "km_apart",
]


def distance_km(first: tuple[float, float], second: tuple[float, float]) -> float:
    """Return the distance in km between two (latitude, longitude) points on the Earth."""
    lat1, lng1, lat2, lng2 = (math.radians(value) for value in (*first, *second))
    half = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(half))


def _describe_street(filings: pd.DataFrame) -> dict:
    dates = filings["contribution_receipt_date"].astype(str).str[:10]
    points = filings[["latitude", "longitude"]].dropna()
    return {
        "city": filings["contributor_city"].mode().iloc[0],
        "filings": len(filings),
        "first": dates.min(),
        "last": dates.max(),
        "months": set(dates.str[:7]),
        "point": tuple(points.iloc[0]) if len(points) else None,
    }


def _pair_row(house: tuple, street_a: str, a: dict, street_b: str, b: dict) -> list:
    km_apart = round(distance_km(a["point"], b["point"]), 3) if a["point"] and b["point"] else ""
    return [
        *house,
        street_a,
        a["city"],
        a["filings"],
        a["first"],
        a["last"],
        street_b,
        b["city"],
        b["filings"],
        b["first"],
        b["last"],
        bool(a["months"] & b["months"]),
        km_apart,
    ]


def find_house_spellings(df: pd.DataFrame) -> pd.DataFrame:
    """Return one row per two streets that one confirmed donor files at one house number in one ZIP."""
    street = df["contributor_street_1"].fillna("").astype(str)
    house = street.map(house_number)
    people = (
        df["entity_type"].eq("INDIVIDUAL")
        & df["identity_status"].eq("confirmed")
        & df["contributor_zip"].fillna("").ne("")
        & house.ne("")
        & ~foreign_address_mask(df)
    )
    filings = df[people].assign(house=house[people])
    group = ["donor_key", "contributor_zip", "house"]
    streets_per_house = filings.groupby(group)["contributor_street_1"].transform("nunique")
    rows = []
    for (donor_key, zipcode, number), own in filings[streets_per_house > 1].groupby(group):
        described = {text: _describe_street(part) for text, part in own.groupby("contributor_street_1")}
        # The spelling filed most first.
        order = sorted(described, key=lambda text: (-described[text]["filings"], text))
        name = own["contributor_name"].mode().iloc[0]
        for street_a, street_b in combinations(order, 2):
            house_id = (donor_key, name, zipcode, number)
            rows.append(_pair_row(house_id, street_a, described[street_a], street_b, described[street_b]))
    found = pd.DataFrame(rows, columns=COLUMNS)
    return found.sort_values(["filings_b", "donor_key"], ascending=[False, True], kind="stable")


def write_house_spellings(df: pd.DataFrame) -> None:
    """Write data/reports/house_spellings.csv."""
    found = find_house_spellings(df)
    write_csv_atomic(found, HOUSE_SPELLINGS_CSV)
    logger.info("Houses filed under two streets, for review: %s (%s)", f"{len(found):,}", HOUSE_SPELLINGS_CSV.name)
