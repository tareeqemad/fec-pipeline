"""Read each filing's work boxes, then employer status by donor."""

import re
from collections import defaultdict
from dataclasses import dataclass

import numpy as np
import pandas as pd

from fec.cleaning import companies
from fec.shared import filing_columns, rules, text_tools, word_lists

_EMPLOYER_STATUS_OF = {word: value for word, value in word_lists.get_word_map("status_words").items() if value}
# Replaced in file order, before any other entity is dropped.
_HTML_ENTITIES = word_lists.get_word_map("html_entities")
# A web form's unchosen menu left before the text.
_FORM_MENU_PREFIXES = word_lists.get_ordered_words("form_menu_prefixes")
_STATUS_OF_LETTERS = {text_tools.keep_letters(status): status for status in word_lists.STATUS_WORDS}
# A box text this short or shorter names nothing.
_LONGEST_EMPTY_TEXT = 2
_FILED_BOXES = ["contributor_employer", "contributor_occupation"]
_NON_JOB_VALUES = word_lists.STATUS_WORDS | {""}


# The rows of occupations.csv, by text.
@dataclass(frozen=True)
class Occupations:
    readings: dict[str, str]
    # The work status a text states (MYSELF is SELF-EMPLOYED).
    statuses: dict[str, str]
    # The category of each text that has one.
    categories: dict[str, str]


# What the reviewed rules say about a work text.
@dataclass(frozen=True)
class WorkRules:
    company_names: companies.CompanyNames
    occupations: Occupations


# What one box text names.
@dataclass(frozen=True)
class BoxReading:
    company: str = ""
    job: str = ""
    status: str = ""
    category: str = ""


# Read occupations.csv; stop on a contradiction.
def build_occupations(rows: list[dict]) -> Occupations:
    for row in rows:
        if row["text"] != tidy_box_text(row["text"]):
            raise ValueError(f"{row['where']} names {row['text']!r}, which no filed box keeps once tidied")
    readings = {
        row["text"]: ("" if row["occupation"] == rules.CLEAR else row["occupation"])
        for row in rows
        if row["occupation"]
    }
    further = sorted(wording for wording in set(readings.values()) if readings.get(wording, wording) != wording)
    if further:
        raise ValueError(f"occupations.csv: these wordings are read again as another text: {further[:5]}")
    categories_of_job = defaultdict(set)
    for row in rows:
        shown = readings.get(row["text"], row["text"])
        if shown:
            categories_of_job[shown].add(row["category"])
    two = sorted(job for job, categories in categories_of_job.items() if len(categories) > 1)
    if two:
        raise ValueError(f"occupations.csv: these jobs have two categories: {two[:5]}")
    return Occupations(
        readings=readings,
        statuses={row["text"]: row["status"] for row in rows if row["status"]},
        categories={row["text"]: row["category"] for row in rows if row["category"]},
    )


# Read the rows of filing_corrections.csv by sub_id.
def build_filing_corrections(rows: list[dict]) -> pd.DataFrame:
    columns = ["sub_id", *_FILED_BOXES, "occupation_category"]
    return pd.DataFrame(rows, columns=columns, dtype=object).set_index("sub_id")


# Write the reviewed work boxes of each named filing.
def apply_filing_corrections(df: pd.DataFrame, corrections: pd.DataFrame) -> None:
    sub_ids = df["sub_id"]
    for column in _FILED_BOXES:
        cells = corrections.loc[corrections[column].ne(""), column]
        cells = cells.where(cells.str.upper().ne(rules.CLEAR), pd.NA)
        found = sub_ids[sub_ids.isin(cells.index)]
        df.loc[found.index, column] = found.map(cells)


# Return the category a row gives its filing, by sub_id.
def get_reviewed_categories(corrections: pd.DataFrame) -> pd.Series:
    return corrections.loc[corrections["occupation_category"].ne(""), "occupation_category"]


# Set every person's company, occupation, category and status.
def read_work(df: pd.DataFrame, work_rules: WorkRules, reviewed_categories: pd.Series) -> None:
    people = df[df["entity_type"].eq("INDIVIDUAL")]
    employers = people["contributor_employer"].map(tidy_box_text)
    occupations = people["contributor_occupation"].map(tidy_box_text)
    first, last = (
        text_tools.fill_text(people["contributor_first_name"]),
        text_tools.fill_text(people["contributor_last_name"]),
    )
    filed = list(zip(employers, occupations, first, last, strict=True))
    read = {boxes: read_filing_work(*boxes, work_rules) for boxes in set(filed)}
    columns = ["_company", "contributor_occupation", "occupation_category", "_work_status"]
    work = pd.DataFrame([read[boxes] for boxes in filed], index=people.index, columns=columns)
    work["contributor_occupation"] = work["contributor_occupation"].replace("", np.nan)
    work["occupation_category"] = people["sub_id"].map(reviewed_categories).fillna(work["occupation_category"])
    work["_employer_text"], work["_occupation_text"] = employers, occupations
    df[["_company", "_work_status", "_employer_text", "_occupation_text"]] = ""
    df[["contributor_occupation", "occupation_category"]] = None
    df.loc[people.index, work.columns] = work


# Return a box text tidied, or empty for no answer.
def tidy_box_text(text: object) -> str:
    if not isinstance(text, str):
        return ""
    tidy = text.strip().upper()
    for entity, written in _HTML_ENTITIES.items():
        tidy = tidy.replace(entity, written)
    tidy = re.sub(r"&[A-Z]+;|[{}]", "", tidy)
    for prefix in _FORM_MENU_PREFIXES:
        tidy = tidy.removeprefix(prefix).strip()
    tidy = re.sub(r"[.,;:/\\]+\s*$", "", tidy)
    tidy = " ".join(tidy.split())
    return "" if tidy in word_lists.MISSING_VALUES or tidy.replace(".", "") in word_lists.MISSING_VALUES else tidy


# Return one filing's company, occupation, category and status.
def read_filing_work(employer: str, occupation: str, first: str, last: str, work_rules: WorkRules) -> tuple:
    filer = (first, last)
    in_employer = read_box(employer, True, work_rules, filer)
    in_occupation = read_box(occupation, False, work_rules, filer)
    status = _choose_status({in_employer.status, in_occupation.status})
    company = in_employer.company or in_occupation.company
    shown = in_occupation
    if in_occupation.job in _NON_JOB_VALUES and in_employer.job not in _NON_JOB_VALUES:
        shown = in_employer
    if shown.job:
        return company, shown.job, shown.category, status
    return company, "", work_rules.occupations.categories.get(status, "NO OCCUPATION"), status


# Read one tidied box text by lookup.
def read_box(text: str, employer: bool, work_rules: WorkRules, filer: tuple[str, str] = ("", "")) -> BoxReading:
    if not text:
        return BoxReading()
    key = companies.get_employer_key(text)
    names_nothing = len(text) <= _LONGEST_EMPTY_TEXT or not re.search(r"[A-Z]", text) or "@" in text
    names = work_rules.company_names
    known = key in names.rename_keys or (employer and not names_nothing and key in names.known_keys)
    company = companies.get_employer_spelling(text, names) if known else ""
    occupation = _read_occupation(text, company, work_rules.occupations)
    if occupation is not None:
        return occupation
    if company or names_nothing:
        return BoxReading(company)
    if _names_the_filer(text, *filer):
        return BoxReading(status="SELF-EMPLOYED")
    if employer:
        return BoxReading(companies.get_employer_spelling(text, names))
    return BoxReading(job=text)


# Read occupation rules before considering misspelled statuses.
def _read_occupation(text: str, company: str, occupations: Occupations) -> BoxReading | None:
    if text in occupations.readings or text in occupations.statuses or text in occupations.categories:
        job = occupations.readings.get(text, "" if company else text)
        category = occupations.categories.get(text, "")
        status = occupations.statuses.get(text) or next(
            (each for each in (job, category) if each in word_lists.STATUS_WORDS), ""
        )
        return BoxReading(company, job, status, category)
    status = _STATUS_OF_LETTERS.get(text_tools.keep_letters(text))
    if status is None:
        return None
    status = occupations.statuses.get(status, status)
    return BoxReading(company, status, status, occupations.categories.get(status, ""))


# Say whether a text is the filer's own name.
def _names_the_filer(text: str, first: str, last: str) -> bool:
    given = _get_full_words(first)
    own = given | _get_full_words(last)
    return bool(given) and _get_full_words(text) == own and not word_lists.LEGAL_SUFFIX_RE.search(text)


# Return the words of a name, without initials.
def _get_full_words(text: str) -> frozenset[str]:
    return frozenset(word for word in text_tools.NOT_A_LETTER_RE.sub(" ", text.upper()).split() if len(word) > 1)


# Rank: retired, any other status without work, self-employed.
def _choose_status(statuses: set[str]) -> str:
    if "RETIRED" in statuses:
        return "RETIRED"
    if statuses - {"", "SELF-EMPLOYED"}:
        return "NOT EMPLOYED"
    return "SELF-EMPLOYED" if "SELF-EMPLOYED" in statuses else ""


# Write each filing's employer, status and previous employer.
def resolve_employers(df: pd.DataFrame, reviewed_rows: tuple[dict, ...], work_rules: WorkRules) -> None:
    company = companies.apply_donor_rows(df, work_rules.company_names)
    status = df["_work_status"].map(_EMPLOYER_STATUS_OF)
    df["previous_employer"] = find_previous_employers(df, company, status, reviewed_rows, work_rules)
    df["employer_status"] = status
    working = ~status.isin(["retired", "not_employed"]) & company.ne("")
    df["contributor_employer"] = company.where(working, np.nan)


# Retired: reviewed company, its own, else the last earlier.
def find_previous_employers(
    df: pd.DataFrame, company: pd.Series, status: pd.Series, reviewed_rows: tuple[dict, ...], work_rules: WorkRules
) -> pd.Series:
    people = df["entity_type"].eq("INDIVIDUAL")
    own = company.where(people & status.ne("not_employed"), "")
    earlier = _find_earlier_company(df[people], own[people]).reindex(df.index, fill_value="")
    donor_of = filing_columns.map_donor_keys(df)
    reviewed = df["donor_key"].map(_map_reviewed_employers(reviewed_rows, donor_of, work_rules))
    of_donor = reviewed.fillna(own.where(own.ne(""), earlier))
    confirmed = df["identity_status"].eq("confirmed")
    return of_donor.where(confirmed, own).where(people & status.eq("retired"), "")


# Return the company the donor's last earlier filing names.
def _find_earlier_company(df: pd.DataFrame, named: pd.Series) -> pd.Series:
    filings = df[["donor_key", "contribution_receipt_date", "sub_id"]].assign(company=named.replace("", pd.NA))
    ordered = filings.sort_values(["contribution_receipt_date", "sub_id"])
    named_so_far = ordered.groupby("donor_key")["company"].ffill()
    named_before = named_so_far.groupby(ordered["donor_key"]).shift()
    return named_before.reindex(df.index).fillna("")


# Return the reviewed previous employer of each donor.
def _map_reviewed_employers(reviewed_rows: tuple[dict, ...], donors: dict, work_rules: WorkRules) -> dict:
    reviewed = []
    for row in reviewed_rows:
        text = tidy_box_text(row["previous_employer"])
        company = "" if text == rules.CLEAR else read_box(text, True, work_rules).company
        reviewed.append((row["sub_id"], company))
    return rules.map_rules_to_donors(reviewed, donors, "previous employer")
