"""The word lists of words.csv, and the states."""

import logging
from functools import cache

from fec.shared import files, paths

logger = logging.getLogger(__name__)


# Read every row of words.csv, grouped by list.
@cache
def _read_words_by_list() -> dict[str, tuple[dict, ...]]:
    grouped = {}
    for row in files.read_rows(paths.WORDS):
        grouped.setdefault(row["list"], []).append(row)
    return {name: tuple(rows) for name, rows in grouped.items()}


# Return the rows of one named list.
def get_word_rows(name: str) -> tuple[dict, ...]:
    rows = _read_words_by_list().get(name)
    if not rows:
        logger.error("words.csv has no list named %s", name)
        raise SystemExit(1)
    return rows


# Return the words of one named list, in file order.
def get_ordered_words(name: str) -> tuple[str, ...]:
    return tuple(row["word"] for row in get_word_rows(name))


# Return the words of one named list.
def get_words(name: str) -> frozenset[str]:
    return frozenset(get_ordered_words(name))


# Map each word of one list to its meaning.
def get_word_map(name: str) -> dict[str, str]:
    found = {}
    for row in get_word_rows(name):
        if row["word"] in found:
            logger.error("words.csv list %s has %r twice: one decision is one row", name, row["word"])
            raise SystemExit(1)
        found[row["word"]] = row["means"]
    return found


MISSING_VALUES = get_words("missing_values")
STATUS_WORDS = get_words("status_words")
LEGAL_FORMS = get_words("legal_forms")
# The FEC's state code of an address abroad.
ABROAD_STATE_CODE = "ZZ"
# A street number's ordinal ending, as a pattern: 78TH, 1ST.
ORDINAL_ENDING = "(?:" + "|".join(sorted(set(get_word_map("address_ordinal_ending").values()))) + ")"
_STATES = files.read_rows(paths.STATES)
US_STATES = frozenset(row["code"] for row in _STATES)
US_TERRITORIES = frozenset(row["code"] for row in _STATES if row["territory"])
