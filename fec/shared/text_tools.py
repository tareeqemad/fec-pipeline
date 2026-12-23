"""Small text helpers, for one text or a column."""

import re
from typing import Any

import pandas as pd

# The letter-and-digit words of uppercase text.
WORD_TOKEN_RE = re.compile(r"[A-Z0-9]+")
NOT_A_LETTER_RE = re.compile(r"[^A-Z]")


# Uppercase text with single spaces; '' for a missing value.
def uppercase_text(value: Any) -> str:
    return " ".join(str(value or "").upper().split())


# Return only the capital letters of a text.
def keep_letters(text: str) -> str:
    return NOT_A_LETTER_RE.sub("", text)


# Fill blanks with '' and read every value as text.
def fill_text(values: pd.Series) -> pd.Series:
    return values.fillna("").astype(str)


# Fill blanks with '' and trim spaces.
def strip_text(values: pd.Series) -> pd.Series:
    return fill_text(values).str.strip()


# Fill blanks, trim spaces and uppercase text.
def uppercase_series(values: pd.Series) -> pd.Series:
    return strip_text(values).str.upper()
