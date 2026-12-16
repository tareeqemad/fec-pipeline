"""A filing's employer and occupation, read from its own two boxes by lookup.

Each box text is tidied (capitals, entities, spaces, end punctuation), then looked up:
    employer_rules.csv      a row names the text as a company, under its reviewed name: in the employer box any row
                            joining names (a donor's own row too), in the occupation box a "rename" row
    occupations.csv         the text as a job (its wording and category), a status it states, or nothing
    status_word             a status filed with a slip (RETIERD, SELF EMOLYED)
A text with none of these is a company in the employer box and a job, as filed, in the occupation box, unless it
has one or two characters, no letter or an email address (it names nothing) or is the filer's own name (the filer
is self-employed).

The filing's work status is the first its boxes state of: retired, not employed, self-employed. Its company is the
employer box's, else the occupation box's; its occupation is the occupation box's job, else the employer box's,
else the status the occupation box states. An empty occupation takes the category of the status, else NO
OCCUPATION. Nothing here reads another filing: a donor's reviewed company rows apply once donors are known
(apply_donor_company_rows), and the work status and previous employer are written by resolve_employers.
"""

import re
from dataclasses import dataclass

import numpy as np
import pandas as pd

from fec.cleaning.work.company_names import CompanyNames, employer_rule_key, reviewed_employer_name
from fec.cleaning.work.occupations import Occupations
from fec.cleaning.work.status_spellings import status_word
from fec.common.text import filled_text, name_words_without_initials
from fec.common.words import LEGAL_SUFFIX_RE, ordered_words, word_map, words

# A box that holds no answer at all (N/A, NONE, INFORMATION REQUESTED).
MISSING_VALUES = words("missing_values")
# RETIRED, SELF-EMPLOYED and the statuses of a filer with no work (NOT EMPLOYED, HOMEMAKER, STUDENT).
STATUS_WORDS = words("status_words")
# Replaced in file order, before any other entity is dropped.
_HTML_ENTITIES = word_map("html_entities")
# A web form's unchosen menu left before the text.
_FORM_MENU_PREFIXES = ordered_words("form_menu_prefixes")


@dataclass(frozen=True)
class WorkRules:
    """What the reviewed rules say about a work text: employer_rules.csv and occupations.csv."""

    company_names: CompanyNames
    occupations: Occupations


@dataclass(frozen=True)
class BoxReading:
    """What one box text names: a company, a job (the wording shown), a status, the job's category."""

    company: str = ""
    job: str = ""
    status: str = ""
    category: str = ""


def tidy_box_text(text: object, employer: bool) -> str:
    """Return a box text in capitals, entities written out, single spaces, no end punctuation; '' for no answer.

    Digits after a word are keying noise in an occupation (OWNER3, DENTIST 3779), part of a name in an employer
    (ROC360).
    """
    if not isinstance(text, str):
        return ""
    tidy = text.strip().upper()
    for entity, written in _HTML_ENTITIES.items():
        tidy = tidy.replace(entity, written)
    tidy = re.sub(r"&[A-Z]+;|[{}]", "", tidy)
    for prefix in _FORM_MENU_PREFIXES:
        tidy = tidy.removeprefix(prefix).strip()
    if not employer:
        tidy = re.sub(r"(\b[A-Z]{3,})\d+\b", r"\1", tidy)
        tidy = re.sub(r"^([A-Z ]+?)\s+\d+$", r"\1", tidy)
    tidy = re.sub(r"[.,;:/\\]+\s*$", "", tidy)
    tidy = " ".join(tidy.split())
    return "" if tidy in MISSING_VALUES or tidy.replace(".", "") in MISSING_VALUES else tidy


def read_box(text: str, employer: bool, work: WorkRules, filer: tuple[str, str] = ("", "")) -> BoxReading:
    """Read one tidied box text by lookup; employer says which box it was filed in, filer is (first, last name)."""
    if not text:
        return BoxReading()
    key = employer_rule_key(text)
    # One or two characters, no letter or an email address name nothing, unless a rename row says otherwise (HP).
    names_nothing = len(text) <= 2 or not re.search(r"[A-Z]", text) or "@" in text
    company = ""
    if key in work.company_names.companies or (
        employer and not names_nothing and key in work.company_names.employer_names
    ):
        company = reviewed_employer_name(text, work.company_names)
    occupations = work.occupations
    if text in occupations.readings or text in occupations.statuses or text in occupations.categories:
        # A text a company row names is a job only when its row gives the wording (PRESIDENT, ACME INC).
        job = occupations.readings.get(text, "" if company else text)
        category = occupations.categories.get(text, "")
        # The status the row states: its status, else a wording or a category that is one (SELF-EMPLOYED).
        status = occupations.statuses.get(text) or next((each for each in (job, category) if each in STATUS_WORDS), "")
        return BoxReading(company, job, status, category)
    slip = status_word(text)
    if slip:
        slip = occupations.statuses.get(slip, slip)
        return BoxReading(company, slip, slip, occupations.categories.get(slip, ""))
    if company or names_nothing:
        return BoxReading(company)
    if _names_the_filer(text, *filer):
        return BoxReading(status="SELF-EMPLOYED")
    if employer:
        return BoxReading(reviewed_employer_name(text, work.company_names))
    return BoxReading(job=text)


def _names_the_filer(text: str, first: str, last: str) -> bool:
    # The filer's own name, without a legal form: MICHAEL KOSS, not ROBERT C GILBERT PA.
    own = name_words_without_initials(first, last)
    return (
        bool(name_words_without_initials(first))
        and name_words_without_initials(text) == own
        and (not LEGAL_SUFFIX_RE.search(text))
    )


def _status_of(statuses: set[str]) -> str:
    """Return the first status of: RETIRED, a status of no work (as NOT EMPLOYED), SELF-EMPLOYED."""
    if "RETIRED" in statuses:
        return "RETIRED"
    if statuses - {"", "SELF-EMPLOYED"}:
        return "NOT EMPLOYED"
    return "SELF-EMPLOYED" if "SELF-EMPLOYED" in statuses else ""


def read_filing_work(employer: str, occupation: str, filer: tuple[str, str], work: WorkRules) -> tuple:
    """(company, occupation, category, status) of one filing from its two tidied boxes; filer is (first, last)."""
    in_employer = read_box(employer, True, work, filer)
    in_occupation = read_box(occupation, False, work, filer)
    status = _status_of({in_employer.status, in_occupation.status})
    company = in_employer.company or in_occupation.company
    shown = in_occupation
    if in_occupation.job in ("", *STATUS_WORDS) and in_employer.job not in ("", *STATUS_WORDS):
        shown = in_employer
    if shown.job:
        return company, shown.job, shown.category, status
    return company, "", work.occupations.categories.get(status, "NO OCCUPATION"), status


def read_work(df: pd.DataFrame, work: WorkRules, reviewed_categories: pd.Series) -> None:
    """Set the company, occupation, category and work status of every person from the boxes of their filing.

    contributor_employer holds the company the filing names, whatever its status, so that matching reads it as
    proof; _work_status holds the status; _employer_text keeps the employer box for a donor's reviewed company rows.
    reviewed_categories is the category a row of filing_corrections.csv gives a filing, by sub_id.
    """
    rows = df.index[df["entity_type"].eq("INDIVIDUAL")]
    employers = df.loc[rows, "contributor_employer"].map(lambda text: tidy_box_text(text, employer=True))
    occupations = df.loc[rows, "contributor_occupation"].map(lambda text: tidy_box_text(text, employer=False))
    first = filled_text(df.loc[rows, "contributor_first_name"])
    last = filled_text(df.loc[rows, "contributor_last_name"])
    keys = list(zip(employers, occupations, zip(first, last, strict=True), strict=True))
    read = {key: read_filing_work(*key, work) for key in set(keys)}
    columns = ["contributor_employer", "contributor_occupation", "occupation_category", "_work_status"]
    readings = pd.DataFrame([read[key] for key in keys], index=rows, columns=columns)
    reviewed = df.loc[rows, "sub_id"].astype(str).map(reviewed_categories).dropna()
    readings.loc[reviewed.index, "occupation_category"] = reviewed
    df["_work_status"] = ""
    df["_employer_text"] = ""
    df.loc[rows, columns] = readings
    for column in ("contributor_employer", "contributor_occupation"):
        df.loc[rows, column] = readings[column].replace("", np.nan)
    df.loc[rows, "_employer_text"] = employers
