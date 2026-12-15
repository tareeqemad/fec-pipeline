"""List the houses one donor files under two streets, with what the filings and the map say, for a person to read.

align_houses (fec/cleaning/addresses/donor_addresses.py) joins only the spellings that read the same. Any other two
streets at one house number of one donor, in one ZIP, are a slip (2373 BRODWAY), a cut text, a corner house with
two streets, or a move. A person decides from the filings and the distance between the two map points; a decision
is a row of data/rules/address_rules.csv.
"""

from itertools import combinations

import pandas as pd

from fec.cleaning.addresses.donor_addresses import house_number
from fec.cleaning.addresses.foreign_addresses import foreign_address_mask
from fec.common.files import write_csv_atomic
from fec.common.log import get_logger
from fec.common.places import address_keys, distance_km
from fec.common.settings import HOUSE_SPELLINGS_CSV, RAW_CSV
from fec.common.text import filled_text
from fec.geocoding.addresses_read import house_pairs_left_as_filed

logger = get_logger(__name__)

COLUMNS = [
    "donor_key",
    "contributor_name",
    "state",
    "house",
    "street_a",
    "zip_a",
    "city_a",
    "filings_a",
    "first_a",
    "last_a",
    "street_b",
    "zip_b",
    "city_b",
    "filings_b",
    "first_b",
    "last_b",
    "plus4_a",
    "plus4_b",
    "same_month",
    "km_apart",
    "sub_id_a",
    "sub_id_b",
    "census_a",
    "census_b",
]


def _census_reading(filings: pd.DataFrame, cache: dict) -> str:
    # What the Census geocoder read for the address filed most under this street: Exact, or its own reading.
    key = address_keys(filings).mode().iloc[0]
    entry = cache.get(key, {})
    check = entry.get("census_check", "")
    return f"{check}: {entry['census_address']}" if entry.get("census_address") else check


def read_filed_plus4() -> pd.Series:
    """Return the four digits after the ZIP that each filing gave (data/raw), by sub_id; clean.py keeps five."""
    raw = pd.read_csv(RAW_CSV, dtype=str, usecols=["sub_id", "contributor_zip"], keep_default_na=False)
    digits = raw["contributor_zip"].str.replace(r"\D", "", regex=True)
    return pd.Series(digits.str[5:].where(digits.str.len() == 9, "").to_numpy(), index=raw["sub_id"])


def _describe_street(filings: pd.DataFrame, cache: dict, plus4: pd.Series) -> dict:
    filed_plus4 = sorted(set(filings["sub_id"].astype(str).map(plus4).dropna()) - {""})
    dates = filings["contribution_receipt_date"].astype(str).str[:10]
    points = filings[["latitude", "longitude"]].dropna()
    return {
        "city": filings["contributor_city"].mode().iloc[0],
        "filings": len(filings),
        "first": dates.min(),
        "last": dates.max(),
        "months": set(dates.str[:7]),
        "point": tuple(points.iloc[0]) if len(points) else None,
        "sub_id": str(filings["sub_id"].iloc[0]),
        "census": _census_reading(filings, cache),
        "plus4": " ".join(filed_plus4),
    }


def _pair_row(house: tuple, place_a: tuple, a: dict, place_b: tuple, b: dict) -> list:
    km_apart = round(distance_km(a["point"], b["point"]), 3) if a["point"] and b["point"] else ""
    return [
        *house,
        *place_a,
        a["city"],
        a["filings"],
        a["first"],
        a["last"],
        *place_b,
        b["city"],
        b["filings"],
        b["first"],
        b["last"],
        a["plus4"],
        b["plus4"],
        bool(a["months"] & b["months"]),
        km_apart,
        a["sub_id"],
        b["sub_id"],
        a["census"],
        b["census"],
    ]


def find_house_spellings(
    df: pd.DataFrame, cache: dict, plus4: pd.Series, foreign_filings: frozenset[str], left_as_filed: tuple[dict, ...]
) -> pd.DataFrame:
    """Return one row per two places (street and ZIP) that one confirmed donor files at one house number.

    A pair a person read and left as filed (left_as_filed, read_addresses_left_as_filed) is not listed.
    """
    street = filled_text(df["contributor_street_1"])
    house = street.map(house_number)
    people = (
        df["entity_type"].eq("INDIVIDUAL")
        & df["identity_status"].eq("confirmed")
        & df["contributor_zip"].fillna("").ne("")
        & house.ne("")
        & ~foreign_address_mask(df, foreign_filings)
    )
    filings = df[people].assign(house=house[people])
    group = ["donor_key", "contributor_state", "house"]
    place = ["contributor_street_1", "contributor_zip"]
    street_and_zip = filings["contributor_street_1"] + " " + filings["contributor_zip"]
    places_per_house = street_and_zip.groupby([filings[column] for column in group]).transform("nunique")
    read = house_pairs_left_as_filed(left_as_filed, dict(zip(df["sub_id"].astype(str), df["donor_key"], strict=True)))
    rows = []
    for (donor_key, state, number), own in filings[places_per_house > 1].groupby(group):
        described = {spot: _describe_street(part, cache, plus4) for spot, part in own.groupby(place)}
        # The spelling filed most first.
        order = sorted(described, key=lambda text: (-described[text]["filings"], text))
        name = own["contributor_name"].mode().iloc[0]
        for place_a, place_b in combinations(order, 2):
            if (donor_key, *place_a, *place_b) in read:
                continue
            house_id = (donor_key, name, state, number)
            rows.append(_pair_row(house_id, place_a, described[place_a], place_b, described[place_b]))
    found = pd.DataFrame(rows, columns=COLUMNS)
    return found.sort_values(["filings_b", "donor_key"], ascending=[False, True], kind="stable")


def write_house_spellings(
    df: pd.DataFrame, cache: dict, foreign_filings: frozenset[str], left_as_filed: tuple[dict, ...]
) -> None:
    """Write data/reports/house_spellings.csv, with what the Census read for each spelling (geocode cache)."""
    found = find_house_spellings(df, cache, read_filed_plus4(), foreign_filings, left_as_filed)
    write_csv_atomic(found, HOUSE_SPELLINGS_CSV)
    logger.info("Houses filed under two streets, for review: %s (%s)", f"{len(found):,}", HOUSE_SPELLINGS_CSV.name)
