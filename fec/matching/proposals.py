"""List the donors that may be one person but share no proof, for a person to read (identity_proposals.csv).

Four kinds of rows, most money first:
    proposed_merge      the donors of the two filings of a merge_keys row nobody has read (review_status proposed),
                        with its evidence and source. The owner's reading turns it into a reviewed row, or deletes it.
    no_shared_proof     two donors of candidate names (one name, or a nickname or a typo of it) filed in one state,
                        with no shared street, ZIP5 or employer: matching did not join them. One name in two ZIPs of
                        one city is such a pair, since a profile is one name in one ZIP5. A reviewed merge_keys row
                        joins them; a separate row records that they were read apart.
    proof_not_joined    two donors of candidate names who share a street, ZIP5 or employer in the cleaned file and
                        were not joined: pairs of one proof that together would join what a separate row keeps
                        apart, or a donor's own company row (anchor_sub_id), applied once donors are known, that
                        makes two employer texts one (LSV, LSV ASSET MANAGEMENT). A reviewed merge_keys row joins
                        them.
    employer_only_join  two profiles matching joined on a shared employer alone, whose filings name no common
                        state: one donor now, read so a separate row can part them if they are two people. The row
                        stays, run after run, until a reviewed merge_keys row naming a filing of each side takes the
                        pair off the list.
A pair is listed once: a proposed row takes the place of its pair in the other kinds. A pair a separate row keeps
apart is not listed: matching does not note it.
Each row shows both sides as filed: names, cities, ZIPs, streets, employers, first and last date, filings, money,
and the distance between their nearest two homes when the geocode cache places both.
"""

import pandas as pd

from fec.common.places import address_keys, distance_km
from fec.geocoding.coordinate_checks import accepted_coordinates
from fec.matching.identity_rules import IdentityRules
from fec.matching.proof import proof_of_filings, share_proof

# What each side shows, as filed: the column of the report -> the column of the cleaned file.
_LISTED = {
    "name": "contributor_name",
    "cities": "contributor_city",
    "zips": "contributor_zip",
    "streets": "contributor_street_1",
    "employers": "contributor_employer",
}
_SIDE_COLUMNS = ["donor_key", *_LISTED, "dates", "filings", "money", "anchor_sub_id"]
PROPOSAL_COLUMNS = [
    "kind",
    "money",
    "distance_km",
    *(f"{column}_{side}" for column in _SIDE_COLUMNS for side in "ab"),
    "evidence",
    "source",
]


def identity_proposals(cleaned: pd.DataFrame, geocode_cache: dict, identity_rules: IdentityRules) -> pd.DataFrame:
    """Return the rows of identity_proposals.csv from the cleaned filings (with the columns matching notes)."""
    people = cleaned[cleaned["entity_type"].eq("INDIVIDUAL") & cleaned["identity_status"].eq("confirmed")].copy()
    people["_address_key"] = address_keys(people)
    points = {key: accepted_coordinates(key, geocode_cache.get(key)) for key in people["_address_key"].unique()}
    by_key = dict(tuple(people.groupby("donor_key")))
    key_of = dict(zip(people["sub_id"].astype(str), people["donor_key"], strict=True))
    rows, listed = [], set()
    for proposal in identity_rules.proposed_merges:
        key_a, key_b = key_of.get(proposal["sub_id_a"]), key_of.get(proposal["sub_id_b"])
        # Two filings already of one donor, or a filing held or gone, leave nothing to decide.
        if key_a and key_b and key_a != key_b:
            listed.add(tuple(sorted((key_a, key_b))))
            sides = (by_key[key_a], by_key[key_b])
            rows.append(_proposal_row("proposed_merge", *sides, points, proposal["evidence"], proposal["source"]))
    # A pair a reviewed row or another proven path already joined is no longer a question.
    unjoined = {tuple(sorted(keys)) for keys in _noted_pairs(people, "_unproven_with", key_of) if keys[0] != keys[1]}
    for key_a, key_b in sorted(unjoined - listed):
        side_a, side_b = by_key[key_a], by_key[key_b]
        kind = (
            "proof_not_joined" if share_proof(proof_of_filings(side_a), proof_of_filings(side_b)) else "no_shared_proof"
        )
        rows.append(_proposal_row(kind, side_a, side_b, points))
    by_profile = dict(tuple(people.groupby("_profile_id")))
    profile_of = dict(zip(people["sub_id"].astype(str), people["_profile_id"], strict=True))
    reviewed = {frozenset(profile_of.get(sub_id) for sub_id in merge) for merge in identity_rules.merges}
    for profile_a, profile_b in _noted_pairs(people, "_employer_join_with", profile_of):
        side_a, side_b = by_profile[profile_a], by_profile[profile_b]
        # Joined on an employer alone with no common state, until a reviewed row joins the pair.
        no_common_state = not set(side_a["contributor_state"].dropna()) & set(side_b["contributor_state"].dropna())
        if frozenset((profile_a, profile_b)) not in reviewed and no_common_state:
            rows.append(_proposal_row("employer_only_join", side_a, side_b, points))
    report = pd.DataFrame(rows, columns=PROPOSAL_COLUMNS)
    return report.sort_values(["money", "donor_key_a", "donor_key_b"], ascending=[False, True, True])


def _noted_pairs(people: pd.DataFrame, column: str, side_of: dict) -> list[tuple]:
    """Return, as (side, side), the pairs matching noted in column, both of whose filings are listed in side_of."""
    noted = zip(people["sub_id"].astype(str), people[column].fillna(""), strict=True)
    pairs = [(sub_id, other) for sub_id, others in noted for other in others.split()]
    return [(side_of[a], side_of[b]) for a, b in pairs if side_of.get(a) and side_of.get(b)]


def _proposal_row(
    kind: str, side_a: pd.DataFrame, side_b: pd.DataFrame, points: dict, evidence: str = "", source: str = ""
) -> dict:
    row = {"kind": kind, "evidence": evidence, "source": source}
    for side, filings in (("a", side_a), ("b", side_b)):
        row[f"donor_key_{side}"] = filings["donor_key"].iloc[0]
        for column, filed in _LISTED.items():
            texts = filings[filed].dropna().astype(str)
            row[f"{column}_{side}"] = _listed(texts.str[:5] if column == "zips" else texts)
        days = pd.to_datetime(filings["contribution_receipt_date"], errors="coerce").dropna()
        row[f"dates_{side}"] = f"{days.min():%Y-%m-%d} to {days.max():%Y-%m-%d}" if len(days) else ""
        row[f"filings_{side}"] = len(filings)
        row[f"money_{side}"] = round(filings["contribution_receipt_amount"].astype(float).sum(), 2)
        row[f"anchor_sub_id_{side}"] = str(filings["sub_id"].astype(str).min())
    row["money"] = round(row["money_a"] + row["money_b"], 2)
    homes_a = [points[key] for key in set(side_a["_address_key"]) if points.get(key)]
    homes_b = [points[key] for key in set(side_b["_address_key"]) if points.get(key)]
    if homes_a and homes_b:
        row["distance_km"] = round(min(distance_km(home_a, home_b) for home_a in homes_a for home_b in homes_b), 1)
    return row


def _listed(texts: pd.Series) -> str:
    texts = texts.str.strip()
    return " | ".join(sorted(set(texts[texts.ne("")])))
