"""List the addresses a person should read: data/reports/address_review.csv.

Two kinds of rows (reason):
    no_map       an address no map found: no lookup found it, or the Census did not find it exactly
    two_streets  one donor's house number in one state filed under two places (street and ZIP) that the pass by donor
                 (fec/cleaning/addresses/donor_addresses.py) did not join: a slip (2373 BRODWAY), two streets (E and
                 W MERRILL ST), a number split by a space (10 17 and 1017 GREENTREE DR), a move, or one street under
                 two ZIPs; with the distance of their map points
A decision is a row of data/rules/address_rules.csv: a fix, or a left_as_filed row, which takes the address (no
other_street) or the house pair (other_street, and other_zip when the ZIPs differ, for the donor of anchor_sub_id)
off the list.
"""

import re
from itertools import combinations

import pandas as pd

from fec.cleaning.addresses.donor_addresses import house_number
from fec.common.files import write_csv_atomic
from fec.common.log import get_logger
from fec.common.places import address_keys, distance_km, is_abroad
from fec.common.settings import ADDRESS_REVIEW_CSV
from fec.common.text import filled_text
from fec.geocoding.coordinate_checks import accepted_coordinates, can_have_point

logger = get_logger(__name__)

COLUMNS = [
    "reason",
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
    "other_street",
    "other_zip",
    "other_filings",
    "other_sub_id",
    "km_apart",
]


def write_address_review(df: pd.DataFrame, cache: dict, left_as_filed: tuple[dict, ...]) -> None:
    """Write the addresses no map found and the houses one donor files under two places, for a person to read."""
    rows = [*_addresses_no_map_found(df, cache, left_as_filed), *_houses_under_two_places(df, cache, left_as_filed)]
    write_csv_atomic(pd.DataFrame(rows, columns=COLUMNS), ADDRESS_REVIEW_CSV)
    if rows:
        logger.info("Addresses for review: %s (%s)", f"{len(rows):,}", ADDRESS_REVIEW_CSV.name)


def _what_the_census_read(entry: dict) -> list:
    return [entry.get("lookup_status", ""), entry.get("census_check", ""), entry.get("census_address", "")]


def _addresses_no_map_found(df: pd.DataFrame, cache: dict, left_as_filed: tuple[dict, ...]) -> list[list]:
    # An address OpenStreetMap or Google placed at its house number exists, even when the Census writes it another
    # way (2165 MAYA PALM DR E for 2165 E MAYA PALM DR) or does not know it.
    keys = address_keys(df)[~is_abroad(df)]
    filings = keys.value_counts()
    read = {"|".join((row["street"], row["city"], row["state"], row["zip"])) for row in left_as_filed}
    first_sub_id = df.loc[keys.index, "sub_id"].groupby(keys).first()
    donors = df.loc[keys.index, "donor_key"].groupby(keys).agg(lambda found: " ".join(sorted(set(found))))
    rows = []
    for key in filings.index:
        entry = cache.get(key, {})
        not_found = entry.get("lookup_status") == "not_found"
        census_missed = entry.get("census_check") in ("Non_Exact", "Tie", "No_Match")
        if not (not_found or census_missed) or not can_have_point(key) or key in read:
            continue
        if accepted_coordinates(key, entry) is None:
            found_by = [filings[key], donors[key], first_sub_id[key]]
            rows.append(["no_map", *key.split("|"), *_what_the_census_read(entry), *found_by, "", "", "", "", ""])
    return rows


def _km_apart(filed_a: pd.DataFrame, filed_b: pd.DataFrame) -> float | str:
    # The distance between the map points of two places, or empty when one has none.
    points = [filed[["latitude", "longitude"]].dropna() for filed in (filed_a, filed_b)]
    if not (len(points[0]) and len(points[1])):
        return ""
    return round(distance_km(tuple(points[0].iloc[0]), tuple(points[1].iloc[0])), 3)


def _one_house_number(street_a: str, street_b: str) -> bool:
    # Two streets filed at one house number: the same first number, or the same digits read across a space (10 17
    # GREENTREE DR and 1017 GREENTREE DR). Only a listing: nothing is joined by it.
    numbers = (house_number(street_a), house_number(street_b))
    return all(numbers) and (numbers[0] == numbers[1] or _leading_digits(street_a) == _leading_digits(street_b))


def _leading_digits(street: str) -> str:
    return re.sub(r"\D", "", re.match(r"[\d\s-]*", street).group())


def _houses_under_two_places(df: pd.DataFrame, cache: dict, left_as_filed: tuple[dict, ...]) -> list[list]:
    # Every two places of one confirmed donor's house number in one state, the place filed most first; a pair a
    # person read and left as filed is not listed.
    donor_of_filing = dict(zip(df["sub_id"].astype(str), df["donor_key"], strict=True))
    read = set()
    for row in left_as_filed:
        if row["other_street"]:
            donor, other_zip = donor_of_filing.get(row["anchor_sub_id"], ""), row["other_zip"] or row["zip"]
            read |= {(donor, row["street"], row["zip"], row["other_street"], other_zip)}
            read |= {(donor, row["other_street"], other_zip, row["street"], row["zip"])}
    house = filled_text(df["contributor_street_1"]).map(house_number)
    people = df["identity_status"].eq("confirmed") & filled_text(df["contributor_zip"]).ne("") & house.ne("")
    filings = df[people].assign(key=address_keys(df[people]))
    rows = []
    for donor, own in filings.groupby(["donor_key", "contributor_state"]):
        places = own.groupby(["contributor_street_1", "contributor_zip"])
        if places.ngroups < 2:
            continue
        counted = sorted(places, key=lambda place: (-len(place[1]), place[0]))
        for (place_a, filed_a), (place_b, filed_b) in combinations(counted, 2):
            if not _one_house_number(place_a[0], place_b[0]) or (donor[0], *place_a, *place_b) in read:
                continue
            a = filed_a.iloc[0]
            rows.append(
                [
                    "two_streets",
                    a["contributor_street_1"],
                    filed_a["contributor_city"].mode().iloc[0],
                    a["contributor_state"],
                    a["contributor_zip"],
                    *_what_the_census_read(cache.get(a["key"], {})),
                    len(filed_a),
                    donor[0],
                    a["sub_id"],
                    *place_b,
                    len(filed_b),
                    filed_b["sub_id"].iloc[0],
                    _km_apart(filed_a, filed_b),
                ]
            )
    return sorted(rows, key=lambda row: (-row[13], row[9]))
