"""Classify employers as active, retired, self-employed or not working."""

import re
from functools import lru_cache

import pandas as pd

from fec.cleaning.work.status_spellings import status_word
from fec.vocabulary.work_words import (
    ADMIN_NOTE_EMPLOYER_RE,
    JOB_TITLE_HEADS,
    JOB_TITLE_MODIFIERS,
    JUNK_EMPLOYER_RE,
    NOT_REAL_EMPLOYER,
    SKIP_EMPLOYERS,
    STATUS_WORDS,
)

# The statuses of a donor with no work: NOT EMPLOYED, UNEMPLOYED, HOMEMAKER, HOUSEWIFE, STUDENT.
_NO_WORK_WORDS = STATUS_WORDS - {"RETIRED", "SELF-EMPLOYED"}
# a run of one letter, typed twice or more
_DOUBLED_LETTER_RE = re.compile(r"([A-Z])\1+")
_EMAIL_RE = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")


def _read_status_text(value: object) -> str:
    return "" if pd.isna(value) else str(value).strip().upper()


def collapse_doubled_letters(text: str) -> str:
    """Doubled letters typed once: 'NNONE' -> 'NONE'."""
    return _DOUBLED_LETTER_RE.sub(r"\1", text)


def _is_title_word(word: str, last: bool) -> bool:
    return word in JOB_TITLE_HEADS or (not last and word in JOB_TITLE_MODIFIERS)


def is_job_title(text: str) -> bool:
    """All title words, the last one naming a job."""
    words = re.findall(r"[A-Z0-9&]+", text)
    return bool(words) and all(_is_title_word(word, index == len(words) - 1) for index, word in enumerate(words))


@lru_cache(maxsize=32768)
def _names_no_company(upper: str) -> bool:
    # Ignore terminal punctuation on statuses/admin notes, not punctuation inside names.
    canonical = re.sub(r"\s*;\s*", "; ", upper).rstrip(" .;,:!?")
    letters = re.sub(r"[^A-Z0-9]", "", upper)
    # One character names no company.
    return (
        len(letters) < 2
        or canonical in NOT_REAL_EMPLOYER
        or bool(ADMIN_NOTE_EMPLOYER_RE.fullmatch(canonical))
        or bool(JUNK_EMPLOYER_RE.fullmatch(upper) or _EMAIL_RE.fullmatch(upper))
        or is_job_title(canonical)
        or bool(status_word(canonical))
        or collapse_doubled_letters(canonical) in SKIP_EMPLOYERS
    )


def is_real_employer(employer: object) -> bool:
    """Whether a value can be an employer name: known non-company values are rejected, others are not verified."""
    if pd.isna(employer):
        return False
    return not _names_no_company(re.sub(r"\s+", " ", str(employer)).strip().upper())


def classify_employer_status(
    employer: object, occupation: object = "", category: object = "", status: object = ""
) -> str:
    """Return the work status a filing gives: the status read from its employer box, its occupation, its category.

    status is what read_work took out of the employer box (RETIRED beside LAWYER); a roster gives its employer
    text in employer instead. RETIRED as the occupation with no employer is retired too.
    """
    employer_text = _read_status_text(status) or _read_status_text(employer)
    occupation_text, category_text = _read_status_text(occupation), _read_status_text(category)
    if "RETIRED" in (employer_text, category_text):
        return "retired"
    if {employer_text, occupation_text, category_text} & _NO_WORK_WORDS:
        return "not_employed"
    if "SELF-EMPLOYED" in (employer_text, category_text):
        return "self_employed"
    return "active" if is_real_employer(employer) else "missing"


def classify_employer_statuses(df: pd.DataFrame) -> pd.Series:
    """Classify every row in a frame."""
    columns = ["contributor_employer", "contributor_occupation", "occupation_category", "_work_status"]
    statuses = [classify_employer_status(*fields) for fields in df[columns].itertuples(index=False, name=None)]
    return pd.Series(statuses, index=df.index)


def current_employer_name(status: object, employer: object) -> str:
    """Return a real current company, only when the status permits one."""
    if status not in {"active", "self_employed"} or not is_real_employer(employer):
        return ""
    return str(employer).strip()


def referenced_employers(df: pd.DataFrame) -> set[str]:
    """Companies the final database must contain."""
    rows = df[df["entity_type"].eq("INDIVIDUAL")]
    work = rows[["employer_status", "contributor_employer"]].itertuples(index=False)
    names = {current_employer_name(status, employer) for status, employer in work} - {""}
    retired = rows[rows["employer_status"].eq("retired")]["previous_employer"]
    names.update(str(name).strip() for name in retired if is_real_employer(name))
    return names
