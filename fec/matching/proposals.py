"""List the donors that may be one person but share no proof, for a person to read (identity_proposals.csv).

Two kinds of rows, most money first:
    no_shared_proof     two donors whose names scored as one person, with no shared street, ZIP5 or employer:
                        matching did not join them. A reviewed merge_keys row joins them.
    proof_below_line    two donors who share a street, ZIP5 or employer but scored under the line (a common name
                        at one employer, in two cities). A reviewed merge_keys row joins them.
    one_name_one_city   one donor, one name in one city, whose filings fall in parts with no shared street,
                        ZIP5 or employer, two of them naming an employer: one person who moved or changed jobs,
                        or two people. A reviewed separate row (with the two ZIPs) separates them.
Each row shows both sides as filed: names, cities, ZIPs, streets, employers, first and last date, filings, money,
and the distance between their nearest two homes when the geocode cache places both.
"""

import math

import pandas as pd

from fec.geocoding.coordinate_checks import accepted_coordinates
from fec.matching.name_compare import normalize_employer
from fec.vocabulary.work_words import SKIP_EMPLOYERS

EARTH_RADIUS_KM = 6371.0
PROPOSAL_COLUMNS = [
    "kind",
    "money",
    "distance_km",
    "donor_key_a",
    "donor_key_b",
    "name_a",
    "name_b",
    "cities_a",
    "cities_b",
    "zips_a",
    "zips_b",
    "streets_a",
    "streets_b",
    "employers_a",
    "employers_b",
    "dates_a",
    "dates_b",
    "filings_a",
    "filings_b",
    "money_a",
    "money_b",
    "anchor_sub_id_a",
    "anchor_sub_id_b",
]


def identity_proposals(cleaned: pd.DataFrame, geocode_cache: dict) -> pd.DataFrame:
    """Return the rows of identity_proposals.csv from the cleaned filings (with _unproven_with and _profile_id)."""
    people = cleaned[cleaned["entity_type"].eq("INDIVIDUAL") & cleaned["identity_status"].eq("confirmed")].copy()
    people["_address_key"] = _address_keys(people)
    people["_employer_proof"] = _employer_proof(people["contributor_employer"])
    people["_zip5"] = people["contributor_zip"].fillna("").astype(str).str[:5]
    points = {key: accepted_coordinates(key, geocode_cache.get(key)) for key in people["_address_key"].unique()}
    rows = [*_no_shared_proof_rows(people, points), *_one_name_one_city_rows(people, points)]
    report = pd.DataFrame(rows, columns=PROPOSAL_COLUMNS)
    return report.sort_values(["money", "donor_key_a", "donor_key_b"], ascending=[False, True, True])


def _address_keys(df: pd.DataFrame) -> pd.Series:
    # The key the geocode cache uses: street|city|state|zip, as geocode.py builds it.
    address = df[["contributor_street_1", "contributor_city", "contributor_state", "contributor_zip"]]
    return address.fillna("").astype(str).agg("|".join, axis=1)


def _employer_proof(employers: pd.Series) -> pd.Series:
    """Return the employer as matching compares it, or empty when it names none (RETIRED, SELF-EMPLOYED)."""
    upper = employers.fillna("").astype(str).str.strip().str.upper()
    real = upper.ne("") & ~upper.isin(SKIP_EMPLOYERS)
    return upper.where(real, "").map(lambda employer: normalize_employer(employer) if employer else "")


def _no_shared_proof_rows(people: pd.DataFrame, points: dict) -> list[list]:
    key_of_sub_id = dict(zip(people["sub_id"].astype(str), people["donor_key"], strict=True))
    pairs = set()
    for sub_id, others in zip(people["sub_id"].astype(str), people["_unproven_with"].fillna(""), strict=True):
        for other in others.split():
            key_a, key_b = key_of_sub_id.get(sub_id), key_of_sub_id.get(other)
            # A pair a reviewed row or another proven path already joined is no longer a question.
            if key_a and key_b and key_a != key_b:
                pairs.add(tuple(sorted((key_a, key_b))))
    by_key = dict(tuple(people.groupby("donor_key")))
    rows = []
    for key_a, key_b in sorted(pairs):
        side_a, side_b = by_key[key_a], by_key[key_b]
        kind = "proof_below_line" if _share_proof(side_a, side_b) else "no_shared_proof"
        rows.append(_proposal_row(kind, side_a, side_b, points))
    return rows


def _share_proof(side_a: pd.DataFrame, side_b: pd.DataFrame) -> bool:
    """Return whether two donors' filings share a street, a ZIP5 or an employer."""
    for column in ("contributor_street_1", "_zip5", "_employer_proof"):
        values_a = set(side_a[column].fillna("").astype(str)) - {""}
        values_b = set(side_b[column].fillna("").astype(str)) - {""}
        if values_a & values_b:
            return True
    return False


def _one_name_one_city_rows(people: pd.DataFrame, points: dict) -> list[list]:
    rows = []
    # A profile (one name in one place) is one donor without a pair to score: its parts are read here.
    for _, filings in people[people["_profile_id"].notna()].groupby("_profile_id"):
        parts = _parts_without_shared_proof(filings)
        with_employer = [part for part in parts if part["_employer_proof"].ne("").any()]
        if len(with_employer) >= 2:
            largest = sorted(with_employer, key=lambda part: -part["contribution_receipt_amount"].astype(float).sum())
            rows.append(_proposal_row("one_name_one_city", largest[0], largest[1], points))
    return rows


def _parts_without_shared_proof(filings: pd.DataFrame) -> list[pd.DataFrame]:
    """Split one donor's filings into parts that no shared street, ZIP5 or employer links."""
    part_of = {}

    def root(node: tuple) -> tuple:
        while part_of.setdefault(node, node) != node:
            node = part_of[node]
        return node

    streets = filings["contributor_street_1"].fillna("").astype(str)
    zips = filings["contributor_zip"].fillna("").astype(str).str[:5]
    for street, zip5, employer in zip(streets, zips, filings["_employer_proof"], strict=True):
        street_node = root(("street", street))
        if len(zip5) == 5:
            part_of[street_node] = root(("zip", zip5))
        if employer:
            part_of[root(("street", street))] = root(("employer", employer))
    part = streets.map(lambda street: root(("street", street)))
    return [group for _, group in filings.groupby(part)]


def _proposal_row(kind: str, side_a: pd.DataFrame, side_b: pd.DataFrame, points: dict) -> list:
    money_a = round(side_a["contribution_receipt_amount"].astype(float).sum(), 2)
    money_b = round(side_b["contribution_receipt_amount"].astype(float).sum(), 2)
    return [
        kind,
        round(money_a + money_b, 2),
        _nearest_distance_km(side_a["_address_key"], side_b["_address_key"], points),
        side_a["donor_key"].iloc[0],
        side_b["donor_key"].iloc[0],
        _listed(side_a["contributor_name"]),
        _listed(side_b["contributor_name"]),
        _listed(side_a["contributor_city"]),
        _listed(side_b["contributor_city"]),
        _listed(side_a["contributor_zip"].astype(str).str[:5]),
        _listed(side_b["contributor_zip"].astype(str).str[:5]),
        _listed(side_a["contributor_street_1"]),
        _listed(side_b["contributor_street_1"]),
        _listed(side_a["contributor_employer"]),
        _listed(side_b["contributor_employer"]),
        _date_span(side_a["contribution_receipt_date"]),
        _date_span(side_b["contribution_receipt_date"]),
        len(side_a),
        len(side_b),
        money_a,
        money_b,
        str(side_a["sub_id"].astype(str).min()),
        str(side_b["sub_id"].astype(str).min()),
    ]


def _listed(values: pd.Series) -> str:
    texts = values.dropna().astype(str).str.strip()
    return " | ".join(sorted(set(texts[texts.ne("")])))


def _date_span(dates: pd.Series) -> str:
    days = pd.to_datetime(dates, errors="coerce").dropna()
    if days.empty:
        return ""
    return f"{days.min():%Y-%m-%d} to {days.max():%Y-%m-%d}"


def _nearest_distance_km(keys_a: pd.Series, keys_b: pd.Series, points: dict) -> float | None:
    points_a = [points[key] for key in set(keys_a) if points.get(key)]
    points_b = [points[key] for key in set(keys_b) if points.get(key)]
    if not points_a or not points_b:
        return None
    return round(min(_distance_km(point_a, point_b) for point_a in points_a for point_b in points_b), 1)


def _distance_km(point_a: tuple[float, float], point_b: tuple[float, float]) -> float:
    """Great-circle distance between two (latitude, longitude) points (the haversine formula)."""
    lat_a, lng_a = map(math.radians, point_a)
    lat_b, lng_b = map(math.radians, point_b)
    across_latitude = math.sin((lat_b - lat_a) / 2) ** 2
    across_longitude = math.cos(lat_a) * math.cos(lat_b) * math.sin((lng_b - lng_a) / 2) ** 2
    half_chord = across_latitude + across_longitude
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(half_chord))
