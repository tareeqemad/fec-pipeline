"""Write the addresses a person must read."""

import logging
import re
from itertools import combinations, product

import pandas as pd

from fec.cleaning import addresses
from fec.geocoding import map_points
from fec.matching import keys
from fec.shared import files, filing_columns, paths

logger = logging.getLogger(__name__)

_CENSUS_MISSES = ("Non_Exact", "Tie", "No_Match")
_REVIEW_PLACE = ["reason", "street", "city", "state", "zip", "lookup_status", "census_check", "census_address"]
_REVIEW_FILINGS = ["filings", "donor_keys", "sub_id", "other_street", "other_zip", "other_filings", "other_sub_id"]
_REVIEW_COLUMNS = [*_REVIEW_PLACE, *_REVIEW_FILINGS, "km_apart"]
# The digits, spaces and hyphens a street starts with.
_LEADING_NUMBER_RE = re.compile(r"[\d\s-]*")
_NOT_A_DIGIT_RE = re.compile(r"\D")


# Write the addresses a person must read.
def write_address_review(
    df: pd.DataFrame, cache: dict[str, dict], left_as_filed: list[dict], held_keys: set[str]
) -> None:
    confirmed = ~keys.find_held_filings(df, held_keys)
    rows = [
        *_find_unmapped_addresses(df, cache, left_as_filed),
        *_find_split_houses(df[confirmed], cache, left_as_filed),
    ]
    blank = dict.fromkeys(_REVIEW_COLUMNS, "")
    report = pd.DataFrame([blank | row for row in rows], columns=_REVIEW_COLUMNS)
    files.write_csv_atomic(paths.ADDRESS_REVIEW_REPORT, report)
    if rows:
        logger.info(
            "Addresses a person must read: %s (data/reports/%s)", f"{len(rows):,}", paths.ADDRESS_REVIEW_REPORT.name
        )


# List the addresses no map service placed.
def _find_unmapped_addresses(df: pd.DataFrame, cache: dict[str, dict], left_as_filed: list[dict]) -> list[dict]:
    filings = df["_address_key"].value_counts()
    read = {"|".join((row["street"], row["city"], row["state"], row["zip"])) for row in left_as_filed}
    by_key = df.groupby("_address_key")
    first_sub_id, donors_at = by_key["sub_id"].first(), by_key["donor_key"]
    rows = []
    for key in filings.index:
        entry = cache.get(key, {})
        missed = entry.get("lookup_status") == "not_found" or entry.get("census_check") in _CENSUS_MISSES
        if (
            missed
            and map_points.can_have_point(key)
            and key not in read
            and map_points.get_accepted_coordinates(key, entry) is None
        ):
            place = dict(zip(("street", "city", "state", "zip"), map_points.split_address_key(key), strict=True))
            donors = " ".join(sorted(set(donors_at.get_group(key))))
            found_by = {"filings": filings[key], "donor_keys": donors, "sub_id": first_sub_id[key]}
            rows.append({"reason": "no_map", **place, **_get_census_result(entry), **found_by})
    return rows


# Return the lookup status and Census check of an entry.
def _get_census_result(entry: dict) -> dict:
    return {column: entry.get(column, "") for column in ("lookup_status", "census_check", "census_address")}


# List one donor's house filed under two places.
def _find_split_houses(df: pd.DataFrame, cache: dict[str, dict], left_as_filed: list[dict]) -> list[dict]:
    read = _read_house_pairs(df, left_as_filed)
    house = df["contributor_street_1"].map(addresses.get_house_number)
    has_house = df["contributor_zip"].ne("") & house.ne("")
    filings = df[has_house]
    by_state = ["donor_key", "contributor_state"]
    places_per_donor = filings.groupby(by_state)[["contributor_street_1", "contributor_zip"]].transform("nunique")
    multiple = filings[places_per_donor.gt(1).any(axis=1)]
    rows = []
    for (donor, _state), own in multiple.groupby(by_state):
        places = list(own.groupby(["contributor_street_1", "contributor_zip"]))
        places.sort(key=lambda place: (-len(place[1]), place[0]))
        for (place_a, filed_a), (place_b, filed_b) in combinations(places, 2):
            if not _is_one_house_number(place_a[0], place_b[0]) or (donor, frozenset((place_a, place_b))) in read:
                continue
            census = _get_census_result(cache.get(filed_a["_address_key"].iloc[0], {}))
            rows.append(_build_split_house_row(filed_a, filed_b) | census)
    return sorted(rows, key=lambda row: (-row["other_filings"], row["donor_keys"]))


# Index reviewed house pairs regardless of filing order.
def _read_house_pairs(df: pd.DataFrame, left_as_filed: list[dict]) -> set[tuple[str, frozenset[tuple[str, str]]]]:
    donor_of = filing_columns.map_donor_keys(df)
    read = set()
    for row in left_as_filed:
        if row["other_street"]:
            donor, other_zip = donor_of.get(row["anchor_sub_id"], ""), row["other_zip"] or row["zip"]
            pair = frozenset(((row["street"], row["zip"]), (row["other_street"], other_zip)))
            read.add((donor, pair))
    return read


# Return the review row of a house under two places.
def _build_split_house_row(filed_a: pd.DataFrame, filed_b: pd.DataFrame) -> dict:
    first, other = filed_a.iloc[0], filed_b.iloc[0]
    return {
        "reason": "two_streets",
        "street": first["contributor_street_1"],
        "city": filed_a["contributor_city"].mode().iloc[0],
        "state": first["contributor_state"],
        "zip": first["contributor_zip"],
        "filings": len(filed_a),
        "donor_keys": first["donor_key"],
        "sub_id": first["sub_id"],
        "other_street": other["contributor_street_1"],
        "other_zip": other["contributor_zip"],
        "other_filings": len(filed_b),
        "other_sub_id": other["sub_id"],
        "km_apart": _measure_distance(filed_a, filed_b),
    }


# Say whether two streets are filed at one number.
def _is_one_house_number(street_a: str, street_b: str) -> bool:
    numbers = (addresses.get_house_number(street_a), addresses.get_house_number(street_b))
    digits = [_NOT_A_DIGIT_RE.sub("", _LEADING_NUMBER_RE.match(street).group()) for street in (street_a, street_b)]
    return numbers[0] == numbers[1] or digits[0] == digits[1]


# Return the distance between two places' map points.
def _measure_distance(filed_a: pd.DataFrame, filed_b: pd.DataFrame) -> float | str:
    points = list(filing_columns.POINT_COLUMNS)
    point_a, point_b = filed_a[points].dropna(), filed_b[points].dropna()
    if point_a.empty or point_b.empty:
        return ""
    return round(map_points.measure_distance_km(tuple(point_a.iloc[0]), tuple(point_b.iloc[0])), 3)


# Fill the distance between the homes of each proposed pair.
def fill_proposal_distances(df: pd.DataFrame) -> None:
    proposals = files.read_text_csv(paths.IDENTITY_PROPOSALS_REPORT)
    sides = [proposals["donor_key_a"], proposals["donor_key_b"]]
    placed = df[df["latitude"].notna() & df["donor_key"].isin(pd.concat(sides))]
    homes = {
        donor: set(filings[list(filing_columns.POINT_COLUMNS)].itertuples(index=False, name=None))
        for donor, filings in placed.groupby("donor_key")
    }
    proposals["distance_km"] = [
        _find_nearest_km(homes.get(donor_a, set()), homes.get(donor_b, set()))
        for donor_a, donor_b in zip(*sides, strict=True)
    ]
    files.write_csv_atomic(paths.IDENTITY_PROPOSALS_REPORT, proposals)


# Return the least distance between two donors' homes, or empty.
def _find_nearest_km(homes_a: set[tuple[float, float]], homes_b: set[tuple[float, float]]) -> float | str:
    distances = [map_points.measure_distance_km(home_a, home_b) for home_a, home_b in product(homes_a, homes_b)]
    return round(min(distances), 1) if distances else ""
