"""A filing's employer and occupation: each box spelled first, then the two settled together.

In order in this file:
    clean_box_text              spelling of one box: entities, keying noise, statuses filed with a slip
    split_self_marker           SELF written beside something else (SELF - ACME LLC, CONSULTANT (SELF-EMPLOYED))
    normalize_occupation_style  separators, joiners, the CO- prefix, compounds, plurals
    settle_work_pair            the two boxes read together, one rule after another
    read_work                   every person's filed pair, each distinct (employer, occupation, filer name) once
"""

import re

import numpy as np
import pandas as pd

from fec.cleaning.work.company_evidence import COMPANY_LEVELS, Filings, WorkRules, company_evidence_level
from fec.cleaning.work.company_names import documented_employer_name, employer_rule_key, reviewed_employer_name
from fec.cleaning.work.employer_status import collapse_doubled_letters, is_job_title, is_real_employer
from fec.cleaning.work.retired import read_retired
from fec.cleaning.work.status_spellings import status_word
from fec.common.text import filled_text, name_words_without_initials, upper_dots_as_spaces, upper_text
from fec.vocabulary.legal_forms import FIRM_WORDS, LEGAL_SUFFIX_RE
from fec.vocabulary.tables import CONFIG_DIR, ordered_words, read_map, read_rows, words
from fec.vocabulary.work_words import (
    ADMIN_NOTE_EMPLOYER_RE,
    JOBS_AS_EMPLOYER,
    JUNK_EMPLOYER_RE,
    MISSING_VALUES,
    OCCUPATION_SPELLINGS,
    REFUSAL_EMPLOYERS,
    ROLE_AS_EMPLOYER,
    SECTOR_AS_EMPLOYER,
    SKIP_EMPLOYERS,
    STATUS_SPELLINGS,
    STATUS_WORDS,
    TEXT_CORRECTIONS,
)

# --- One box: spelling and keying noise ---

_JUNK_TO_NAN = dict.fromkeys(MISSING_VALUES, np.nan)
# Replaced in file order, before any other entity is dropped.
_HTML_ENTITIES = read_map(CONFIG_DIR / "html_entities.csv")
# Trailing digits stuck to a word are keying noise: OWNER3, SELF EMPLOYED47.
_WORD_DIGITS_RE = r"(\b[A-Z]{3,})\d+\b"
# A web form's unchosen menu left before the text.
_FORM_MENU_PREFIXES = words("form_menu_prefixes")


def clean_box_text(series: pd.Series, employer: bool) -> pd.Series:
    """Clean an employer or occupation box with its spelling map; in an employer, trailing digits go before a status."""
    cleaned = series.astype("string").str.strip().str.upper()
    for entity, text in _HTML_ENTITIES.items():
        cleaned = cleaned.str.replace(entity, text, regex=False)
    cleaned = cleaned.str.replace(r"&[A-Z]+;", "", regex=True).str.replace(r"[{}]", "", regex=True)
    for prefix in _FORM_MENU_PREFIXES:
        cleaned = cleaned.str.removeprefix(prefix).str.strip()
    stripped = cleaned.str.replace(_WORD_DIGITS_RE, r"\1", regex=True)
    if employer:
        to_status = stripped.str.strip().isin(SKIP_EMPLOYERS).fillna(False)
        cleaned = cleaned.where(~to_status, stripped)
    else:
        cleaned = stripped
    # trailing punctuation, then double spaces
    cleaned = cleaned.str.replace(r"[\.\,\;\:\/\\]+\s*$", "", regex=True).str.strip()
    cleaned = cleaned.str.replace(r"\s{2,}", " ", regex=True).str.strip()
    spellings = STATUS_SPELLINGS if employer else OCCUPATION_SPELLINGS
    cleaned = cleaned.replace(_JUNK_TO_NAN).replace(spellings)
    # A status filed with a slip (RETIERD, SELF EMPLOYEED) is read as that status, in the form the tables use:
    # UNEMPLOYED is NOT EMPLOYED.
    statuses = {text: status_word(text) for text in cleaned.dropna().unique()}
    slips = {text: STATUS_SPELLINGS.get(status, status) for text, status in statuses.items() if status}
    return cleaned.replace(slips).astype(object)


# --- SELF beside something else ---

# SELF-EMPLOYED written after a name or trade.
_TAIL_RE = re.compile(r"[-,/(:]\s*SELF[\s-]*EMPLOY\w*\W*$")
# SELF written before a name or trade: "SELF - ACME LLC", "SELF EMPLOYED; DENTIST".
_PREFIX_RE = re.compile(r"^SELF(?:[\s-]*EMPLOY\w*)?(?:\s+AND)?[\s,;:/()-]+(?=\S)")
# The whole box is a SELF marker: SELF, SELFF.
_SELF_MARKER_ALONE = words("self_marker_alone")
# A word making the text beside the marker a firm.
_FIRM_WORD_RE = re.compile(r"\b(?:" + "|".join(sorted(FIRM_WORDS)) + r")\b")
_PERSON_TITLES = words("person_titles")


def split_self_marker(value: object) -> tuple[bool, str]:
    """(self_employed, rest): a SELF marker before or after the text, and what else it names."""
    if not isinstance(value, str):
        return False, ""
    upper = upper_dots_as_spaces(value)
    if match := _PREFIX_RE.match(upper):
        return True, upper[match.end() :].strip(" ,;:/()-")
    if match := _TAIL_RE.search(upper):
        return True, upper[: match.start()].strip(" ,;:/()-")
    letters = collapse_doubled_letters(re.sub(r"[^A-Z]", "", upper))
    marked = upper.startswith("SELF:") or letters.startswith("SELFEMPLOY") or upper in _SELF_MARKER_ALONE
    return marked, ""


def firm_after_self_marker(rest: str, work: WorkRules) -> str:
    """Return the firm a SELF marker was written beside (ACME LLC), or '' for a trade (DENTIST) or nothing."""
    if not rest or rest in ROLE_AS_EMPLOYER or rest in JOBS_AS_EMPLOYER or is_job_title(rest):
        return ""
    level = company_evidence_level(rest, work)
    if level in COMPANY_LEVELS or _FIRM_WORD_RE.search(rest):
        return rest
    # DR RICHARD ALPERIN beside SELF is the person, not a firm.
    named = (
        level == "unknown"
        and len(rest.split()) >= 2
        and is_real_employer(rest)
        and not _PERSON_TITLES & set(rest.split())
    )
    return rest if named else ""


# --- Occupation style ---

# Titles combined with "/"; longest first so VICE PRESIDENT wins.
_TITLES = sorted(ordered_words("occupation_titles"), key=len, reverse=True)
_TITLE_ALT = "|".join(re.escape(title) for title in _TITLES)
# whole string = TITLE (& | AND | -) TITLE
_TITLE_PAIR_RE = re.compile(rf"^({_TITLE_ALT})\s*(?:&|\bAND\b|-)\s*({_TITLE_ALT})$")
# CO before a role word is the co- prefix.
_CO_PREFIX_RE = re.compile(r"\bCO\s*-?\s*(?=(?:" + "|".join(ordered_words("co_prefix_roles")) + r")\b)")
# Compound spellings of the same words, anywhere.
_COMPOUNDS = [
    (re.compile(row["pattern"]), row["replacement"]) for row in read_rows(CONFIG_DIR / "occupation_compounds.csv")
]
# Role nouns de-pluralized as the last word, never after OF.
_ROLE_NOUNS = words("role_nouns")
# Last word ending in S, without the S.
_LAST_WORD_RE = re.compile(r"([A-Z]+)S$")


def _depluralize_last_word(value: str) -> str:
    if " OF " in f" {value} ":
        return value
    match = _LAST_WORD_RE.search(value)
    if not match:
        return value
    singular = match.group(1)
    if singular not in _ROLE_NOUNS:
        return value
    # The plural must be the whole last word.
    start = match.start(1)
    if start and value[start - 1].isalpha():
        return value
    return value[:start] + singular


def normalize_occupation_style(value: str) -> str:
    """Apply every style rule to one occupation string."""
    # Separator spacing; short abbreviations like R&D stay tight.
    text = re.sub(r"\s*/+\s*", "/", value)
    text = re.sub(r"\s*&\s*", " & ", text)
    text = re.sub(r"\b([A-Z]{1,2}) & ([A-Z]{1,2})\b", r"\1&\2", text)
    for regex, replacement in _COMPOUNDS:
        text = regex.sub(replacement, text)
    text = _CO_PREFIX_RE.sub("CO-", text)
    text = _TITLE_PAIR_RE.sub(r"\1/\2", text)
    text = _depluralize_last_word(text)
    return re.sub(r"\s{2,}", " ", text).strip()


# --- The two boxes together ---

_JOBS = JOBS_AS_EMPLOYER | ROLE_AS_EMPLOYER
# Jobs filed as the employer, besides the occupations, that swap with a company filed as the occupation.
_SWAP_JOBS = words("swap_job_titles") | _JOBS
_GENERIC_SELF_TAILS = words("generic_self_tails")
# Employer words that themselves say the filer works for themselves.
_SELF_EMPLOYMENT_WORDS = words("self_employment_words")
# Employer abbreviations that are real companies; confirmed entries only.
_OK_SHORT_EMPLOYERS = words("ok_short_employers")
_HOMEMAKER_EMPLOYER_VALUES = words("homemaker_employer_values")
_FINAL_SHORT_OCCUPATIONS = words("final_short_occupations")
_WEB_ARTIFACT_OCCUPATIONS = words("web_artifact_occupations")
# A role, then the company: "PRESIDENT, ACME INC", "CEO AT ACME LLC".
_ROLE_THEN_COMPANY_RE = re.compile(r"^(?P<role>[A-Z][A-Z .&-]*?)\s*(?:,|/|\bAT\b|\bOF\b| - )\s*(?P<company>.+)$")


def names_no_employer(text: str) -> bool:
    """Tell whether a box names nothing: a number, an email, X's, symbols, a date, a short code or a refusal."""
    return bool(text) and (
        "@" in text
        or bool(re.fullmatch(r"X+", text))
        or bool(JUNK_EMPLOYER_RE.match(text))
        or bool(ADMIN_NOTE_EMPLOYER_RE.match(text))
        or (len(text) <= 2 and text not in _OK_SHORT_EMPLOYERS and text not in MISSING_VALUES)
        or " ".join(text.split()) in REFUSAL_EMPLOYERS
    )


def _read_status_words(employer: str, occupation: str, work: WorkRules) -> tuple[str, str]:
    if status_word(employer) == "SELF-EMPLOYED":
        employer = "SELF-EMPLOYED"
    if employer in _HOMEMAKER_EMPLOYER_VALUES:
        employer = "NOT EMPLOYED"
        if occupation in ("", "NOT DISCLOSED", "NOT EMPLOYED"):
            occupation = "HOMEMAKER"
    employer = reviewed_employer_name(employer, work.company_names) if employer else ""
    return employer, occupation


def _is_empty_occupation(occupation: str) -> bool:
    return (
        (len(occupation) <= 2 and occupation not in _FINAL_SHORT_OCCUPATIONS)
        or bool(JUNK_EMPLOYER_RE.match(occupation))
        or occupation in _WEB_ARTIFACT_OCCUPATIONS
        or "@" in occupation
    )


def _clear_boxes_naming_nothing(employer: str, occupation: str, work: WorkRules) -> tuple[str, str]:
    if _is_empty_occupation(occupation):
        occupation = ""
    occupation = re.sub(r"^([A-Z ]+?)\s+\d+$", r"\1", occupation)
    if names_no_employer(employer):
        if employer_rule_key(occupation) == employer_rule_key(employer) and occupation not in work.categories:
            occupation = ""
        employer = documented_employer_name(employer, work.company_names) or ""
    return employer, occupation


def _split_self_employed(employer: str, occupation: str, work: WorkRules) -> tuple[str, str]:
    marked, rest = split_self_marker(employer)
    if not marked or employer == "SELF-EMPLOYED":
        return employer, occupation
    firm = "" if rest in _GENERIC_SELF_TAILS else firm_after_self_marker(rest, work)
    if not occupation:
        occupation = rest if not firm and is_job_title(rest) else ""
    return firm or "SELF-EMPLOYED", occupation


def _settle_same_text(employer: str, occupation: str, first: str, last: str) -> tuple[str, str]:
    same_text = employer_rule_key(employer) == employer_rule_key(occupation)
    if not employer or employer in SKIP_EMPLOYERS or not same_text:
        return employer, occupation
    if occupation in _JOBS or occupation in SECTOR_AS_EMPLOYER or is_job_title(occupation):
        return "", occupation
    # The donor's own name as a whole word: MESSER in MESSER REAL ESTATE VENTURES, not AL in ALLENCOMM.
    if first and last and name_words_without_initials(first, last) & name_words_without_initials(occupation):
        return employer, "SELF-EMPLOYED"
    return employer, ""


def _move_job_as_employer(employer: str, occupation: str, categories: dict[str, str]) -> tuple[str, str]:
    says_self = (
        occupation == "SELF-EMPLOYED"
        or bool({employer, occupation} & _SELF_EMPLOYMENT_WORDS)
        or categories.get(employer) == "SELF-EMPLOYED"
    )
    self_employed = "SELF-EMPLOYED" if says_self else ""
    occupation_open = occupation in ("", "SELF-EMPLOYED", "RETIRED", "NOT EMPLOYED") or (
        occupation in SKIP_EMPLOYERS and occupation not in STATUS_WORDS
    )
    if not occupation_open:
        return self_employed, occupation  # CONSULTANT | INVESTOR
    if occupation in ("RETIRED", "NOT EMPLOYED"):
        return occupation, employer
    return self_employed, employer  # ATTORNEY | (empty)


def _move_job_out_of_employer(employer: str, occupation: str, filings: Filings, work: WorkRules) -> tuple[str, str]:
    if employer in _SWAP_JOBS and (
        occupation == "SELF-EMPLOYED"
        or (occupation not in _SWAP_JOBS and filings.level(occupation, 1, work) in COMPANY_LEVELS)
    ):
        return occupation, TEXT_CORRECTIONS.get(employer, employer)  # ATTORNEY | WOLF RIFKIN LLP
    if employer in _JOBS:
        return _move_job_as_employer(employer, occupation, work.categories)
    if employer in SECTOR_AS_EMPLOYER:
        return "", occupation  # HEALTHCARE | NURSE
    return employer, occupation


def _replace_own_name(employer: str, first: str, last: str, legal_form: bool) -> str:
    first_words = name_words_without_initials(first)
    last_words = name_words_without_initials(last)
    own = first_words | last_words if first_words and last_words else None
    if employer not in SKIP_EMPLOYERS and name_words_without_initials(employer) == own and not legal_form:
        return "SELF-EMPLOYED"
    return employer


def _move_company_out_of_occupation(
    employer: str, occupation: str, name: str, filings: Filings, work: WorkRules
) -> tuple[str, str]:
    level = filings.level(occupation, 2, work) if occupation else ""
    own_employer = (
        (name, employer_rule_key(occupation)) in filings.own
        and employer_rule_key(occupation) != employer_rule_key(employer)
        and not is_job_title(occupation)
        and occupation not in _JOBS
    )
    names_company = level in ("legal_form", "reviewed", "frequent") or (
        level == "named_org" and (own_employer or not employer)
    )
    if not names_company:
        return employer, occupation
    parts = _ROLE_THEN_COMPANY_RE.match(occupation)
    role = parts["role"].strip() if parts else ""
    if role in _JOBS or is_job_title(role):
        company = parts["company"].strip()
    else:
        role, company = "", occupation
    if employer in ("", "SELF-EMPLOYED"):
        employer = company
    elif not role and company_evidence_level(employer, work) == "job":
        # The boxes are swapped: REAL ESTATE MANAGEMENT | SKY MANAGEMENT CORPORATION.
        return company, employer
    elif role and is_real_employer(employer) and employer_rule_key(company) != employer_rule_key(employer):
        # The employer box names another company: the occupation keeps both the role and its company.
        return employer, occupation
    return employer, role


def _fill_from_status(employer: str, occupation: str, work: WorkRules) -> tuple[str, str]:
    if employer and employer != "SELF-EMPLOYED":
        employer = reviewed_employer_name(employer, work.company_names)
    # SELF-EMPLOYED says how a donor works, not what they do: it never fills an empty occupation.
    if not occupation and employer in ("RETIRED", "NOT EMPLOYED"):
        occupation = employer
    if occupation and company_evidence_level(occupation, work) not in ("legal_form", "reviewed"):
        occupation = read_occupation_spelling(occupation)
    return employer, occupation


def read_occupation_spelling(occupation: str) -> str:
    """Return an occupation in the table's style, then its reviewed spelling: MANAGIN PARTNERS, MANAGING PARTNER.

    The reviewed spellings are read once more after the style step, so a plural, a spacing or a compound of a listed
    text needs no row of its own.
    """
    styled = normalize_occupation_style(occupation)
    return TEXT_CORRECTIONS.get(styled, styled)


def settle_work_pair(
    employer: str, occupation: str, filer: tuple[str, str, str], filings: Filings, work: WorkRules
) -> tuple[str, str]:
    """Read the employer and the occupation of one filing together; filer is the filed name, first and last name."""
    name, first, last = filer
    legal_form = bool(LEGAL_SUFFIX_RE.search(employer))
    employer, occupation = _read_status_words(employer, occupation, work)
    employer, occupation = _clear_boxes_naming_nothing(employer, occupation, work)
    employer, occupation = _split_self_employed(employer, occupation, work)
    employer, occupation = _settle_same_text(employer, occupation, first, last)
    employer, occupation = _move_job_out_of_employer(employer, occupation, filings, work)
    employer = _replace_own_name(employer, first, last, legal_form)
    employer, occupation = _move_company_out_of_occupation(employer, occupation, name, filings, work)
    return _fill_from_status(employer, occupation, work)


def companies_named(texts: pd.Series, work: WorkRules) -> pd.Series:
    """Return the company each employer text names, read as the employer box is; '' for a status or a job."""
    filed = pd.Series(texts.dropna().astype(str).unique())
    spelled = clean_box_text(filed, employer=True).fillna("")
    alone = Filings(pd.Series(dtype=str), pd.Series(dtype=str))
    read = (settle_work_pair(text, "", ("", "", ""), alone, work)[0] for text in spelled)
    named = {text: (company if is_real_employer(company) else "") for text, company in zip(filed, read, strict=True)}
    return texts.map(named).fillna("")


def company_named(text: str, work: WorkRules) -> str:
    """Return the company one employer text names, or '' for a status, a job or nothing."""
    return companies_named(pd.Series([text]), work).iloc[0]


def read_work(df: pd.DataFrame, work: WorkRules) -> None:
    """Set the work fields of every person from the employer and occupation they filed."""
    rows = df.index[df["entity_type"].eq("INDIVIDUAL")]
    employers = clean_box_text(df.loc[rows, "contributor_employer"], employer=True)
    occupations = clean_box_text(df.loc[rows, "contributor_occupation"], employer=False)
    # RETIRED, read in both boxes (see fec.cleaning.work.retired).
    filed = list(zip(filled_text(employers), filled_text(occupations), strict=True))
    retired = {pair: read_retired(*pair, work) for pair in set(filed)}
    boxes = pd.DataFrame([retired[pair] for pair in filed], index=rows, columns=["e", "o", "previous", "said_retired"])
    names = upper_text(df.loc[rows, "contributor_name"])
    filings = Filings(names, boxes["e"])
    first = upper_text(df.loc[rows, "contributor_first_name"])
    last = upper_text(df.loc[rows, "contributor_last_name"])
    filers = zip(names, first, last, strict=True)
    keys = list(zip(boxes["e"], boxes["o"], filers, strict=True))
    read = {key: settle_work_pair(*key, filings, work) for key in set(keys)}
    employer = pd.Series([read[key][0] for key in keys], index=rows, dtype=object)
    # A work status filed in the employer box (RETIRED, SELF-EMPLOYED) leaves it for its own column: the box
    # holds a company or nothing, and classify_employer_status reads the status.
    is_status = employer.isin(STATUS_WORDS)
    df["_work_status"] = employer.where(is_status, "").reindex(df.index, fill_value="")
    df.loc[rows, "contributor_employer"] = employer.where(~is_status & employer.ne(""), np.nan)
    occupation = pd.Series([read[key][1] or np.nan for key in keys], index=rows, dtype=object)
    df.loc[rows, "contributor_occupation"] = occupation
    df.loc[rows, "previous_employer"] = boxes["previous"].replace("", np.nan).astype(object)
    df["_retired_marker"] = boxes["said_retired"].reindex(df.index, fill_value=False)
    # A one- or two-letter employer names nothing, unless a reviewed rule of this donor says what it is (NM, TH):
    # the text is kept aside until the donors are known (canonicalize_current_employers).
    short = filled_text(employers)
    dropped = short.str.len().between(1, 2) & df.loc[rows, "contributor_employer"].isna()
    df["_short_employer"] = short.where(dropped).reindex(df.index)
