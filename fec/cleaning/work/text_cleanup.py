"""Text normalization for the employer and occupation boxes."""

import numpy as np
import pandas as pd

from fec.cleaning.work.status_spellings import status_word
from fec.vocabulary.tables import CONFIG_DIR, read_map
from fec.vocabulary.work_words import MISSING_VALUES, OCCUPATION_SPELLINGS, SKIP_EMPLOYERS, STATUS_SPELLINGS

_JUNK_TO_NAN = dict.fromkeys(MISSING_VALUES, np.nan)
# Replaced in file order, before any other entity is dropped.
_HTML_ENTITIES = read_map(CONFIG_DIR / "html_entities.csv")
# Trailing digits stuck to a word are keying noise: OWNER3, SELF EMPLOYED47.
_WORD_DIGITS_RE = r"(\b[A-Z]{3,})\d+\b"


def clean_box_text(series: pd.Series, employer: bool) -> pd.Series:
    """Clean an employer or occupation box with its spelling map; in an employer, trailing digits go before a status."""
    cleaned = series.astype("string").str.strip().str.upper()
    for entity, text in _HTML_ENTITIES.items():
        cleaned = cleaned.str.replace(entity, text, regex=False)
    cleaned = cleaned.str.replace(r"&[A-Z]+;", "", regex=True).str.replace(r"[{}]", "", regex=True)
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
