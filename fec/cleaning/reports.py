"""The reports clean.py writes after the cleaned file: what is still to be read by a person.

Written in this order by main in fec/cleaning/pipeline.py:
write_new_occupations        data/reports/new_occupations.csv, occupations with no category yet, rosters too
write_employer_spellings     data/reports/employer_spellings.csv, company names that may be one company
write_identity_proposals     data/reports/identity_proposals.csv, donors that may be one person, not joined
"""

from itertools import combinations

import pandas as pd

from fec.cleaning.work.company_names import (
    CompanyNames,
    company_spelling_key,
    documented_employer_name,
    employer_rule_key,
    own_spelling_pairs,
)
from fec.common.files import write_csv_atomic
from fec.common.log import get_logger
from fec.common.settings import EMPLOYER_SPELLINGS_CSV, IDENTITY_PROPOSALS_CSV, NEW_OCCUPATIONS_CSV
from fec.common.text import filled_text
from fec.geocoding.pipeline import read_geocode_cache
from fec.matching.identity_rules import IdentityRules
from fec.matching.proposals import identity_proposals

logger = get_logger(__name__)


def write_new_occupations(df: pd.DataFrame, roster_donors: pd.DataFrame) -> None:
    """List the occupations no row of occupations.csv gives a category, most money first, with their filings.

    The filings and the roster people the filings do not know (new_donor_rows), whose job the loader loads like a
    filing's.
    """
    people = pd.concat([df[df["entity_type"].eq("INDIVIDUAL")], roster_donors], ignore_index=True)
    occupation = filled_text(people["contributor_occupation"])
    new = people[occupation.ne("") & filled_text(people["occupation_category"]).eq("")]
    amount = pd.to_numeric(new["contribution_receipt_amount"], errors="coerce").fillna(0)
    report = (
        new.assign(amount=amount)
        .groupby("contributor_occupation")
        .agg(filings=("sub_id", "size"), amount=("amount", "sum"))
    )
    report = report.reset_index().sort_values(["amount", "contributor_occupation"], ascending=[False, True])
    write_csv_atomic(report, NEW_OCCUPATIONS_CSV)
    if len(report):
        logger.info("New occupations: %s (data/reports/new_occupations.csv)", f"{len(report):,}")


REPORT_COLUMNS = [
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
# The FEC's employer field holds 38 characters: a filed text that long may be cut.
FEC_EMPLOYER_LENGTH = 38


def _describe_names(people: pd.DataFrame) -> pd.DataFrame:
    dates = people["contribution_receipt_date"].astype(str).str[:10]
    named = people.assign(date=dates)
    return named.groupby("contributor_employer").agg(
        filings=("sub_id", "size"), first=("date", "min"), last=("date", "max"), donors=("donor_key", "nunique")
    )


def _pair_row(
    name: str, other: str, own: pd.DataFrame, everyone: pd.DataFrame, cut: set, company_names: CompanyNames
) -> dict:
    # own: the names as the donor (or, with no donor, everyone) files them; everyone: how many donors file each.
    row = {"name_a": name, "name_b": other}
    for side, text in (("a", name), ("b", other)):
        row[f"filings_{side}"] = own.at[text, "filings"]
        row[f"first_{side}"] = own.at[text, "first"]
        row[f"last_{side}"] = own.at[text, "last"]
        row[f"donors_{side}"] = everyone.at[text, "donors"]
        row[f"reviewed_{side}"] = documented_employer_name(text, company_names) or ""
    row["cut_at_38"] = " ".join(side for side, text in (("a", name), ("b", other)) if text in cut)
    return row


def _employers_cut_at_the_limit(output: pd.DataFrame, raw: pd.DataFrame) -> set:
    filed = raw.set_index(raw["sub_id"].astype(str))["contributor_employer"].pipe(filled_text)
    long_enough = filed[filed.str.len() >= FEC_EMPLOYER_LENGTH]
    return set(output.loc[output["sub_id"].astype(str).isin(long_enough.index), "contributor_employer"].dropna())


def write_employer_spellings(output: pd.DataFrame, raw: pd.DataFrame, company_names: CompanyNames) -> None:
    """List pairs of employer names that may be one company, one row per pair; a reviewed row decides.

    Code cannot tell whether COMPASS and COMPASS INC are one company: "spelling" joins them, "apart" says a person
    read them as two (for every donor, or with anchor_sub_id for that donor only) and takes them off this list.
    """
    people = output[output["entity_type"].eq("INDIVIDUAL") & output["contributor_employer"].notna()]
    everyone = _describe_names(people)
    cut = _employers_cut_at_the_limit(people, raw)
    rows = []
    # Names apart only by THE or a legal form, whoever files them.
    by_form = everyone.index.to_series().groupby(everyone.index.map(company_spelling_key))
    for _, names in by_form:
        for name, other in combinations(sorted(names), 2):
            if frozenset((employer_rule_key(name), employer_rule_key(other))) not in company_names.apart_for_everyone:
                pair = _pair_row(name, other, everyone, everyone, cut, company_names)
                rows.append({"kind": "legal form or THE", **pair})
    # One donor's two names: a slip, a shorter name, a second name after a separator, initials.
    confirmed = people[people["identity_status"].eq("confirmed")]
    a_filing = confirmed.groupby(confirmed["donor_key"].astype(str))["sub_id"].min().astype(str)
    donors = dict(tuple(confirmed.groupby(confirmed["donor_key"].astype(str))))
    for donor, name, other, kind in own_spelling_pairs(output, company_names):
        if kind == "legal form":
            continue
        own = _describe_names(donors[donor])
        rows.append(
            {
                "kind": kind,
                **_pair_row(name, other, own, everyone, cut, company_names),
                "donor_key": donor,
                "anchor_sub_id": a_filing[donor],
            }
        )
    report = pd.DataFrame(rows, columns=REPORT_COLUMNS).fillna({"donor_key": "", "anchor_sub_id": ""})
    report = report.sort_values(["kind", "name_a", "donor_key"], kind="stable")
    write_csv_atomic(report, EMPLOYER_SPELLINGS_CSV)
    if len(report):
        logger.info(
            "Company names that may be one company: %s pairs (data/reports/employer_spellings.csv)", len(report)
        )


def write_identity_proposals(cleaned: pd.DataFrame, identity_rules: IdentityRules) -> None:
    """List the donors that may be one person and are not joined (fec/matching/proposals.py).

    identity_rules give the merge_keys rows nobody has read, each listed with its evidence, and the separate rows.
    """
    report = identity_proposals(cleaned, read_geocode_cache(), identity_rules)
    write_csv_atomic(report, IDENTITY_PROPOSALS_CSV)
    if len(report):
        logger.info("Donors that may be one person, not joined: %s (data/reports/identity_proposals.csv)", len(report))
