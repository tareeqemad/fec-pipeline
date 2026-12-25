"""Small text helpers, for one text or a column."""

import re

import pandas as pd

# The letter-and-digit words of uppercase text.
WORD_TOKEN_RE = re.compile(r"[A-Z0-9]+")
_NOT_A_LETTER_RE = re.compile(r"[^A-Z]")


# Uppercase text with single spaces.
def uppercase_text(text: str) -> str:
    return " ".join(text.upper().split())


# Return only the capital letters of a text.
def keep_letters(text: str) -> str:
    return _NOT_A_LETTER_RE.sub("", text)


# Trim and uppercase a column.
def uppercase_series(values: pd.Series) -> pd.Series:
    return values.str.strip().str.upper()
