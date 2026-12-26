"""Write the reports clean.py leaves for a person to read."""

import logging
import re
from collections import defaultdict
from functools import cache
from itertools import combinations

import pandas as pd
from rapidfuzz.distance import OSA

from fec.cleaning import companies
from fec.shared import files, filing_columns, paths, word_lists

logger = logging.getLogger(__name__)

_EMPLOYER_SPELLINGS_COLUMNS = [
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
# The FEC cuts an employer at this many characters.
_FEC_EMPLOYER_LENGTH = 38
# Company name lengths that allow one slip, then two.
_SHORTEST_NAME_WITH_A_SLIP = 7
_SHORTEST_NAME_WITH_TWO_SLIPS = 12
# A text shorter than this is not read as initials.
_SHORTEST_INITIALS = 2
_SEPARATORS = word_lists.get_words("company_name_separators")
_SHORT_WORDS = {(row["word"], row["means"]) for row in word_lists.get_word_rows("company_short_words")}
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
# geocode.py fills distance_km.
_PROPOSAL_COLUMNS = [
    "kind",
    "money",
    "distance_km",
    *(f"{column}_{side}" for column in _SIDE_COLUMNS for side in "ab"),
    "evidence",
    "source",
]


# Write each report and log its row count.
def write_reports(
    output: pd.DataFrame,
    left_apart: list[tuple[str, str, str, str]],
    raw: pd.DataFrame,
    company_names: companies.CompanyNames,
    proposed_merges: tuple[dict, ...],
) -> None:
    reports = (
        (paths.COMMITTEE_REVIEW_REPORT, "Receipts with unresolved committee roles", _list_committee_holds(output)),
        (paths.NEW_OCCUPATIONS_REPORT, "New occupations", _list_new_occupations(output)),
        (
            paths.EMPLOYER_SPELLINGS_REPORT,
            "Company names that may be one company",
            _list_employer_spellings(output, raw, company_names),
        ),
        (
            paths.IDENTITY_PROPOSALS_REPORT,
            "Donors that may be one person, not joined",
            list_identity_proposals(output, left_apart, proposed_merges),
        ),
        (paths.NAME_FORMS_REPORT, "Donors filing two first names no nickname links", _list_name_forms(output)),
    )
    for path, what, report in reports:
        files.write_csv_atomic(path, report)
        if len(report):
            logger.info("%s: %s (data/reports/%s)", what, f"{len(report):,}", path.name)


# Keep one row even when both roles need review.
def _list_committee_holds(df: pd.DataFrame) -> pd.DataFrame:
    payer = df["entity_type"].eq("COMMITTEE/PAC") & df["contributor_committee_id"].eq("")
    destination = df["resolution_status"].eq("held")
    columns = [
        "sub_id",
        "transaction_id",
        "recipient_committee",
        "two_year_transaction_period",
        "contribution_receipt_date",
        "contribution_receipt_amount",
        "fec_line_number",
        "fec_memo_code",
        "fec_contributor_id",
        "contributor_committee_id",
        "reported_committee_id",
        "earmarked_committee_id",
        "resolution_status",
    ]
    pending = df.loc[payer | destination, columns].copy()
    pending["payer_held"] = payer.loc[pending.index]
    pending["payer_name"] = df["contributor_last_name"].where(payer, "")
    pending["fec_receipt_text"] = df["fec_receipt_text"]
    pending["source"] = "https://docquery.fec.gov/cgi-bin/fecimg/?" + df["fec_image_number"]
    return pending.sort_values(["contribution_receipt_amount", "sub_id"], ascending=[False, True])


# List occupations without a category row, most money first.
def _list_new_occupations(df: pd.DataFrame) -> pd.DataFrame:
    people = df[df["entity_type"].eq("INDIVIDUAL")]
    occupation = people["contributor_occupation"]
    shown_otherwise = people["_occupation_text"][people["_occupation_text"].ne(occupation)]
    read_otherwise = (set(people["_employer_text"]) | set(shown_otherwise)) - {""}
    new = people[occupation.ne("") & people["occupation_category"].eq("")]
    report = new.groupby("contributor_occupation").agg(
        filings=("sub_id", "size"), amount=("contribution_receipt_amount", "sum")
    )
    report["read_otherwise"] = report.index.isin(read_otherwise)
    return report.reset_index().sort_values(["amount", "contributor_occupation"], ascending=[False, True])


# List employer name pairs that may be one company.
def _list_employer_spellings(
    output: pd.DataFrame, raw: pd.DataFrame, company_names: companies.CompanyNames
) -> pd.DataFrame:
    people = output[output["entity_type"].eq("INDIVIDUAL") & output["contributor_employer"].ne("")]
    everyone = _count_employer_filings(people)
    cut = _find_cut_employers(people, raw)
    rows = []
    by_form = everyone.index.to_series().groupby(everyone.index.map(_get_bare_key))
    for _, spellings in by_form:
        for name, other in combinations(sorted(spellings), 2):
            if not companies.are_kept_apart(name, other, company_names.apart_for_everyone):
                pair = _build_pair_row(name, other, everyone, everyone, cut, company_names)
                rows.append({"kind": "legal form or THE", **pair})
    confirmed = people[people["identity_status"].eq("confirmed")]
    donors = confirmed.groupby("donor_key")
    for donor, name, other, kind in _find_spelling_pairs(output, company_names):
        filings = donors.get_group(donor)
        own = _count_employer_filings(filings)
        pair = _build_pair_row(name, other, own, everyone, cut, company_names)
        rows.append({"kind": kind, **pair, "donor_key": donor, "anchor_sub_id": filings["sub_id"].min()})
    report = pd.DataFrame(rows, columns=_EMPLOYER_SPELLINGS_COLUMNS).fillna({"donor_key": "", "anchor_sub_id": ""})
    return report.sort_values(["kind", "name_a", "donor_key"], kind="stable")


# Return the name without THE and legal form.
def _get_bare_key(name: str) -> str:
    parts = companies.get_employer_key(name).split()
    if len(parts) > 1 and parts[0] == "THE":
        parts = parts[1:]
    while len(parts) > 1 and parts[-1] in word_lists.LEGAL_FORMS:
        parts.pop()
    return " ".join(parts)


# Return the name as the spellings report compares it.
@cache
def _get_compared_key(name: str) -> str:
    return _get_bare_key(name.replace("'", ""))


# Find one donor's employer names that may be one.
def _find_spelling_pairs(df: pd.DataFrame, company_names: companies.CompanyNames) -> list[tuple[str, str, str, str]]:
    named = filing_columns.find_confirmed_people(df) & df["contributor_employer"].ne("")
    filed = df.loc[named, ["donor_key", "contributor_employer"]].drop_duplicates()
    apart_of = companies.find_donor_apart_rows(companies.map_anchors_to_donors(df), company_names)
    pairs = []
    for donor, names in filed.groupby("donor_key")["contributor_employer"]:
        apart = apart_of.get(donor, company_names.apart_for_everyone)
        for name, other in combinations(sorted(names), 2):
            if companies.are_kept_apart(name, other, apart):
                continue
            difference = _explain_difference(_get_compared_key(name), _get_compared_key(other))
            if difference:
                pairs.append((donor, name, other, difference))
    return pairs


# Return what parts two company names of one donor.
def _explain_difference(key: str, other: str) -> str:
    if key == other:
        return ""
    if _is_slip(key, other):
        return "slip"
    if _differ_by_short_words(key, other):
        return "short word"
    shorter, longer = sorted((key, other), key=len)
    if longer.startswith(shorter + " "):
        rest = longer[len(shorter) :].split()
        return "second name after a separator" if rest[0] in _SEPARATORS else "shorter name"
    if len(shorter) >= _SHORTEST_INITIALS and _get_initials(longer) == shorter:
        return "initials"
    return ""


# Return the first letter of each word starting with one.
def _get_initials(text: str) -> str:
    return "".join(word[0] for word in text.split() if word[0].isalpha())


# Say whether two company names are a slip apart.
def _is_slip(one: str, two: str) -> bool:
    if re.sub(r"\D", "", one) != re.sub(r"\D", "", two):
        return False
    if one.replace(" ", "") == two.replace(" ", ""):
        return True
    shorter = min(len(one), len(two))
    allowed = 2 if shorter >= _SHORTEST_NAME_WITH_TWO_SLIPS else 1
    return shorter >= _SHORTEST_NAME_WITH_A_SLIP and OSA.distance(one, two) <= allowed


# Say whether two names differ only by short words.
def _differ_by_short_words(key: str, other: str) -> bool:
    words_a, words_b = key.split(), other.split()
    if len(words_a) != len(words_b):
        return False
    differing = [(a, b) for a, b in zip(words_a, words_b, strict=True) if a != b]
    return bool(differing) and all((a, b) in _SHORT_WORDS or (b, a) in _SHORT_WORDS for a, b in differing)


# Count each employer's filings, dates and donors.
def _count_employer_filings(people: pd.DataFrame) -> pd.DataFrame:
    date = "contribution_receipt_date"
    counts = people.groupby("contributor_employer").agg(
        filings=("sub_id", "size"), first=(date, "min"), last=(date, "max"), donors=("donor_key", "nunique")
    )
    return counts.astype({"first": str, "last": str})


# Return the employers filed at the FEC's length limit.
def _find_cut_employers(output: pd.DataFrame, raw: pd.DataFrame) -> set[str]:
    long_enough = raw.loc[raw["contributor_employer"].str.len() >= _FEC_EMPLOYER_LENGTH, "sub_id"]
    return set(output.loc[output["sub_id"].isin(long_enough), "contributor_employer"]) - {""}


# Return one row of the employer spellings report.
def _build_pair_row(
    name: str,
    other: str,
    own: pd.DataFrame,
    everyone: pd.DataFrame,
    cut: set[str],
    company_names: companies.CompanyNames,
) -> dict:
    row = {"name_a": name, "name_b": other}
    for side, text in (("a", name), ("b", other)):
        row[f"filings_{side}"] = own.at[text, "filings"]
        row[f"first_{side}"] = own.at[text, "first"]
        row[f"last_{side}"] = own.at[text, "last"]
        row[f"donors_{side}"] = everyone.at[text, "donors"]
        row[f"reviewed_{side}"] = companies.find_reviewed_name(text, company_names) or ""
    row["cut_at_38"] = " ".join(side for side, text in (("a", name), ("b", other)) if text in cut)
    return row


# Return the rows of identity_proposals.csv.
def list_identity_proposals(
    cleaned: pd.DataFrame, left_apart: list[tuple[str, str, str, str]], proposed_merges: tuple[dict, ...]
) -> pd.DataFrame:
    people = cleaned[filing_columns.find_confirmed_people(cleaned)]
    by_key = people.groupby("donor_key")
    key_of = filing_columns.map_donor_keys(people)
    proposed = defaultdict(list)
    for row in proposed_merges:
        key_a, key_b = key_of.get(row["sub_id_a"]), key_of.get(row["sub_id_b"])
        if key_a and key_b and key_a != key_b:
            proposed[tuple(sorted((key_a, key_b)))].append(row)
    rows, listed = [], set(proposed)
    for pair, reasons in proposed.items():
        sides = (by_key.get_group(key) for key in pair)
        evidence, source = (" || ".join(row[cell] for row in reasons) for cell in ("evidence", "source"))
        rows.append(_build_proposal_row("proposed_merge", *sides, evidence, source))
    for sub_id_a, sub_id_b, kind, evidence in sorted(left_apart, key=lambda pair: _KINDS_LEFT_APART.index(pair[2])):
        pair = tuple(sorted((key_of[sub_id_a], key_of[sub_id_b])))
        if pair[0] == pair[1] or pair in listed:
            continue
        listed.add(pair)
        sides = (by_key.get_group(key) for key in pair)
        rows.append(_build_proposal_row(kind, *sides, evidence))
    report = pd.DataFrame(rows, columns=_PROPOSAL_COLUMNS)
    return report.sort_values(["money", "donor_key_a", "donor_key_b"], ascending=[False, True, True])


# Return one row of the identity proposals.
def _build_proposal_row(
    kind: str, side_a: pd.DataFrame, side_b: pd.DataFrame, evidence: str = "", source: str = ""
) -> dict:
    row = {"kind": kind, "evidence": evidence, "source": source}
    for side, filings in (("a", side_a), ("b", side_b)):
        row[f"donor_key_{side}"] = filings["donor_key"].iloc[0]
        for column, filed in _LISTED.items():
            row[f"{column}_{side}"] = " | ".join(sorted(set(filings[filed]) - {""}))
        days = filings["contribution_receipt_date"]
        row[f"dates_{side}"] = f"{days.min():%Y-%m-%d} to {days.max():%Y-%m-%d}"
        row[f"filings_{side}"] = len(filings)
        row[f"money_{side}"] = round(filings["contribution_receipt_amount"].sum(), 2)
        row[f"anchor_sub_id_{side}"] = filings["sub_id"].min()
    row["money"] = round(row["money_a"] + row["money_b"], 2)
    return row


# List donors filing unlinked first names, most money first.
def _list_name_forms(matched: pd.DataFrame) -> pd.DataFrame:
    listed = matched[matched["_first_name_forms"].ne("")]
    report = (
        listed.groupby("donor_key")
        .agg(
            shown_name=("contributor_name", "first"),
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
