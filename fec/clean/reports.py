"""Write the reports clean.py leaves for a person to read."""

from __future__ import annotations

from itertools import combinations, product

import pandas as pd

from fec import common, map_points, paths
from fec.clean import work

logger = common.get_logger(__name__)

EMPLOYER_SPELLINGS_COLUMNS = [
    "kind",
    "name_a",
    "name_b",
    "filings_a",
    "filings_b",
    "first_a",
    "last_a",
    "first_b",
    "last_b",
    "donors_a",
    "donors_b",
    "reviewed_a",
    "reviewed_b",
    "cut_at_38",
    "donor_key",
    "anchor_sub_id",
]
FEC_EMPLOYER_LENGTH = 38
# Proposal kinds, the one listed first.
_KINDS_LEFT_APART = ("proof_not_joined", "proof_refused", "no_shared_proof")

_LISTED = {
    "name": "contributor_name",
    "cities": "contributor_city",
    "zips": "contributor_zip",
    "streets": "contributor_street_1",
    "employers": "_company",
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


def write_reports(
    output: pd.DataFrame,
    left_apart: list,
    raw: pd.DataFrame,
    company_names: work.CompanyNames,
    proposed_merges: tuple[dict, ...],
) -> None:
    """Write each report and log its row count."""
    reports = (
        (paths.NEW_OCCUPATIONS_REPORT, "New occupations", list_new_occupations(output)),
        (
            paths.EMPLOYER_SPELLINGS_REPORT,
            "Company names that may be one company",
            list_employer_spellings(output, raw, company_names),
        ),
        (
            paths.IDENTITY_PROPOSALS_REPORT,
            "Donors that may be one person, not joined",
            list_identity_proposals(output, left_apart, map_points.read_geocode_cache(), proposed_merges),
        ),
        (paths.NAME_FORMS_REPORT, "Donors filing two first names no nickname links", list_name_forms(output)),
    )
    for path, what, report in reports:
        common.write_csv_atomic(report, path)
        if len(report):
            logger.info("%s: %s (data/reports/%s)", what, f"{len(report):,}", path.name)


def list_new_occupations(df: pd.DataFrame) -> pd.DataFrame:
    """List occupations without a category row, most money first."""
    people = df[df["entity_type"].eq("INDIVIDUAL")]
    occupation = common.fill_text(people["contributor_occupation"])
    shown_otherwise = people["_occupation_text"][people["_occupation_text"].ne(occupation)]
    read_otherwise = (set(people["_employer_text"]) | set(shown_otherwise)) - {""}
    new = people[occupation.ne("") & common.fill_text(people["occupation_category"]).eq("")]
    report = new.groupby("contributor_occupation").agg(
        filings=("sub_id", "size"), amount=("contribution_receipt_amount", "sum")
    )
    report["read_otherwise"] = report.index.isin(read_otherwise)
    return report.reset_index().sort_values(["amount", "contributor_occupation"], ascending=[False, True])


def list_employer_spellings(output: pd.DataFrame, raw: pd.DataFrame, company_names: work.CompanyNames) -> pd.DataFrame:
    """List employer name pairs that may be one company."""
    people = output[output["entity_type"].eq("INDIVIDUAL") & output["contributor_employer"].notna()]
    everyone = _count_employer_filings(people)
    cut = _find_employers_cut_at_the_limit(people, raw)
    rows = []
    by_form = everyone.index.to_series().groupby(everyone.index.map(work.get_employer_key_without_legal_form))
    for _, spellings in by_form:
        for name, other in combinations(sorted(spellings), 2):
            if not work.are_names_kept_apart(name, other, company_names):
                pair = _build_pair_row(name, other, everyone, everyone, cut, company_names)
                rows.append({"kind": "legal form or THE", **pair})
    confirmed = people[people["identity_status"].eq("confirmed")]
    donors = confirmed.groupby("donor_key")
    a_filing = donors["sub_id"].min()
    for donor, name, other, kind in work.find_donor_spelling_pairs(output, company_names):
        own = _count_employer_filings(donors.get_group(donor))
        pair = _build_pair_row(name, other, own, everyone, cut, company_names)
        rows.append({"kind": kind, **pair, "donor_key": donor, "anchor_sub_id": a_filing[donor]})
    report = pd.DataFrame(rows, columns=EMPLOYER_SPELLINGS_COLUMNS).fillna({"donor_key": "", "anchor_sub_id": ""})
    return report.sort_values(["kind", "name_a", "donor_key"], kind="stable")


def _count_employer_filings(people: pd.DataFrame) -> pd.DataFrame:
    """Count each employer's filings, dates and donors."""
    dates = people["contribution_receipt_date"].astype(str)
    named = people.assign(date=dates)
    return named.groupby("contributor_employer").agg(
        filings=("sub_id", "size"), first=("date", "min"), last=("date", "max"), donors=("donor_key", "nunique")
    )


def _find_employers_cut_at_the_limit(output: pd.DataFrame, raw: pd.DataFrame) -> set:
    """Return the employers filed at the FEC's length limit."""
    filed = common.fill_text(raw.set_index("sub_id")["contributor_employer"])
    long_enough = filed[filed.str.len() >= FEC_EMPLOYER_LENGTH]
    return set(output.loc[output["sub_id"].isin(long_enough.index), "contributor_employer"].dropna())


def _build_pair_row(
    name: str, other: str, own: pd.DataFrame, everyone: pd.DataFrame, cut: set, company_names: work.CompanyNames
) -> dict:
    """Return one row of the employer spellings report."""
    row = {"name_a": name, "name_b": other}
    for side, text in (("a", name), ("b", other)):
        row[f"filings_{side}"] = own.at[text, "filings"]
        row[f"first_{side}"] = own.at[text, "first"]
        row[f"last_{side}"] = own.at[text, "last"]
        row[f"donors_{side}"] = everyone.at[text, "donors"]
        row[f"reviewed_{side}"] = work.find_reviewed_employer_name(text, company_names) or ""
    row["cut_at_38"] = " ".join(side for side, text in (("a", name), ("b", other)) if text in cut)
    return row


def list_identity_proposals(
    cleaned: pd.DataFrame,
    left_apart: list[tuple[str, str, str, str]],
    geocode_cache: dict,
    proposed_merges: tuple[dict, ...],
) -> pd.DataFrame:
    """Return the rows of identity_proposals.csv."""
    people = cleaned[common.find_confirmed_people(cleaned)]
    people["_address_key"] = common.make_address_keys(people)
    points = {
        key: map_points.get_accepted_coordinates(key, geocode_cache.get(key)) for key in people["_address_key"].unique()
    }
    by_key = people.groupby("donor_key")
    key_of = common.map_donor_keys(people)
    rows, listed = [], set()
    for row in proposed_merges:
        key_a, key_b = key_of.get(row["sub_id_a"]), key_of.get(row["sub_id_b"])
        if key_a and key_b and key_a != key_b:
            listed.add(frozenset((key_a, key_b)))
            sides = by_key.get_group(key_a), by_key.get_group(key_b)
            rows.append(_build_proposal_row("proposed_merge", *sides, points, row["evidence"], row["source"]))
    for sub_id_a, sub_id_b, kind, evidence in sorted(left_apart, key=lambda pair: _KINDS_LEFT_APART.index(pair[2])):
        pair = frozenset((key_of.get(sub_id_a), key_of.get(sub_id_b)))
        if None in pair or len(pair) == 1 or pair in listed:
            continue
        listed.add(pair)
        sides = (by_key.get_group(key) for key in sorted(pair))
        rows.append(_build_proposal_row(kind, *sides, points, evidence))
    report = pd.DataFrame(rows, columns=PROPOSAL_COLUMNS)
    return report.sort_values(["money", "donor_key_a", "donor_key_b"], ascending=[False, True, True])


def _build_proposal_row(
    kind: str, side_a: pd.DataFrame, side_b: pd.DataFrame, points: dict, evidence: str = "", source: str = ""
) -> dict:
    """Return one row of the identity proposals."""
    row = {"kind": kind, "evidence": evidence, "source": source}
    homes = []
    for side, filings in (("a", side_a), ("b", side_b)):
        homes.append([points[key] for key in set(filings["_address_key"]) if points.get(key)])
        row[f"donor_key_{side}"] = filings["donor_key"].iloc[0]
        for column, filed in _LISTED.items():
            texts = filings[filed].dropna().str.strip()
            row[f"{column}_{side}"] = " | ".join(sorted(set(texts[texts.ne("")])))
        days = filings["contribution_receipt_date"].dropna()
        row[f"dates_{side}"] = f"{days.min():%Y-%m-%d} to {days.max():%Y-%m-%d}" if len(days) else ""
        row[f"filings_{side}"] = len(filings)
        row[f"money_{side}"] = round(filings["contribution_receipt_amount"].sum(), 2)
        row[f"anchor_sub_id_{side}"] = filings["sub_id"].min()
    row["money"] = round(row["money_a"] + row["money_b"], 2)
    if all(homes):
        row["distance_km"] = round(min(common.measure_distance_km(a, b) for a, b in product(*homes)), 1)
    return row


def list_name_forms(matched: pd.DataFrame) -> pd.DataFrame:
    """List donors filing unlinked first names, most money first."""
    listed = matched[matched["_first_name_forms"].ne("")]
    listed = listed.assign(shown_name=common.show_names(listed))
    report = (
        listed.groupby("donor_key")
        .agg(
            shown_name=("shown_name", "first"),
            forms=("_first_name_forms", "first"),
            reviewed=("_name_reviewed", "first"),
            filings=("sub_id", "size"),
            money=("contribution_receipt_amount", "sum"),
            anchor_sub_id=("sub_id", "min"),
        )
        .reset_index()
        .assign(kind="unlinked_first_names")
    )
    report["reviewed"] = report["reviewed"].map({True: "yes", False: "no"})
    columns = ["kind", "donor_key", "shown_name", "forms", "reviewed", "filings", "money", "anchor_sub_id"]
    return report[columns].sort_values(["reviewed", "money", "donor_key"], ascending=[True, False, True])
