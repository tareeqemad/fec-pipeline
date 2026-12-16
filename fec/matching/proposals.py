"""List the donors that may be one person but share no proof, for a person to read (identity_proposals.csv).

Four kinds of rows, most money first:
    proposed_merge      the donors of the two filings of a merge_keys row nobody has read (review_status proposed),
                        with its evidence and source. The owner's reading turns it into a reviewed row, or deletes it.
    no_shared_proof     two donors whose names scored as one person, with no shared street, ZIP5 or employer:
                        matching did not join them. A reviewed merge_keys row joins them.
    proof_below_line    two donors of such a pair, or of a pair that shared proof and scored under the line (or
                        that pairs of one proof left apart, join_scored_pairs), who share a street, ZIP5 or
                        employer in the cleaned file. A donor's own company row
                        (anchor_sub_id) is applied once donors are known, so matching never read it as proof: it
                        can make two employer texts one here (LSV, LSV ASSET MANAGEMENT). A reviewed merge_keys
                        row joins them.
    one_name_one_city   two donors of one name (last and first) in one city that no kind above lists: a profile
                        is one name in one ZIP5 (2026-12-16), so one name in two ZIPs of a city that shares no
                        proof, or scores under the line, stands as two donors. A reviewed merge_keys row joins
                        them; a separate row records that they were read apart.
A pair is listed once: a proposed row takes the place of its pair in the other kinds. A pair a separate row keeps
apart is not listed.
Each row shows both sides as filed: names, cities, ZIPs, streets, employers, first and last date, filings, money,
and the distance between their nearest two homes when the geocode cache places both.
"""

from itertools import combinations

import pandas as pd

from fec.common.places import address_keys, distance_km
from fec.geocoding.coordinate_checks import accepted_coordinates
from fec.matching.identity_rules import IdentityRules, filings_kept_apart
from fec.matching.name_compare import normalize_name
from fec.matching.proof import proof_of_filings, share_proof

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
    "evidence",
    "source",
]


def identity_proposals(cleaned: pd.DataFrame, geocode_cache: dict, identity_rules: IdentityRules) -> pd.DataFrame:
    """Return the rows of identity_proposals.csv from the cleaned filings (with _unproven_with)."""
    people = cleaned[cleaned["entity_type"].eq("INDIVIDUAL") & cleaned["identity_status"].eq("confirmed")].copy()
    people["_address_key"] = address_keys(people)
    points = {key: accepted_coordinates(key, geocode_cache.get(key)) for key in people["_address_key"].unique()}
    proposed_rows, listed = _proposed_merge_rows(people, points, identity_rules.proposed_merges)
    scored_rows = _no_shared_proof_rows(people, points, listed)
    rows = [*proposed_rows, *scored_rows, *_one_name_one_city_rows(people, points, listed, identity_rules)]
    report = pd.DataFrame(rows, columns=PROPOSAL_COLUMNS)
    return report.sort_values(["money", "donor_key_a", "donor_key_b"], ascending=[False, True, True])


def _proposed_merge_rows(people: pd.DataFrame, points: dict, proposed_merges: tuple[dict, ...]) -> tuple[list, set]:
    key_of_sub_id = dict(zip(people["sub_id"].astype(str), people["donor_key"], strict=True))
    by_key = dict(tuple(people.groupby("donor_key")))
    rows, pairs = [], set()
    for proposal in proposed_merges:
        key_a, key_b = key_of_sub_id.get(proposal["sub_id_a"]), key_of_sub_id.get(proposal["sub_id_b"])
        # Two filings already of one donor, or a filing held or gone, leave nothing to decide.
        if not key_a or not key_b or key_a == key_b:
            continue
        pairs.add(tuple(sorted((key_a, key_b))))
        row = _proposal_row(
            "proposed_merge", by_key[key_a], by_key[key_b], points, proposal["evidence"], proposal["source"]
        )
        rows.append(row)
    return rows, pairs


def _no_shared_proof_rows(people: pd.DataFrame, points: dict, listed: set) -> list[list]:
    """Rows for the pairs matching scored as one person and did not join; each pair goes into listed."""
    key_of_sub_id = dict(zip(people["sub_id"].astype(str), people["donor_key"], strict=True))
    pairs = set()
    for sub_id, others in zip(people["sub_id"].astype(str), people["_unproven_with"].fillna(""), strict=True):
        for other in others.split():
            key_a, key_b = key_of_sub_id.get(sub_id), key_of_sub_id.get(other)
            # A pair a reviewed row or another proven path already joined is no longer a question.
            if key_a and key_b and key_a != key_b:
                pairs.add(tuple(sorted((key_a, key_b))))
    pairs -= listed
    listed |= pairs
    by_key = dict(tuple(people.groupby("donor_key")))
    rows = []
    for key_a, key_b in sorted(pairs):
        side_a, side_b = by_key[key_a], by_key[key_b]
        kind = (
            "proof_below_line" if share_proof(proof_of_filings(side_a), proof_of_filings(side_b)) else "no_shared_proof"
        )
        rows.append(_proposal_row(kind, side_a, side_b, points))
    return rows


def _one_name_one_city_rows(people: pd.DataFrame, points: dict, listed: set, identity_rules: IdentityRules) -> list:
    """Rows for two donors of one name in one city that no other kind lists and no separate row keeps apart."""
    by_key = dict(tuple(people.groupby("donor_key")))
    pairs = set()
    # One name as matching compares it: last and first name, a middle name left aside (COHEN, CHERYL R).
    name = people["contributor_name"].map(normalize_name)
    for _, filings in people.groupby([name, people["contributor_city"], people["contributor_state"]]):
        pairs.update(combinations(sorted(set(filings["donor_key"])), 2))
    rows = []
    for key_a, key_b in sorted(pairs - listed):
        if not filings_kept_apart(by_key[key_a], by_key[key_b], identity_rules):
            rows.append(_proposal_row("one_name_one_city", by_key[key_a], by_key[key_b], points))
    return rows


def _proposal_row(
    kind: str, side_a: pd.DataFrame, side_b: pd.DataFrame, points: dict, evidence: str = "", source: str = ""
) -> list:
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
        evidence,
        source,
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
    return round(min(distance_km(point_a, point_b) for point_a in points_a for point_b in points_b), 1)
