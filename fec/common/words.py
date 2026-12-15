"""The vocabulary the code reads: data/config/words.csv (list, word, means, note), one list per name.

A list name the file lacks stops the run. The legal forms of a company name are derived here, so a form is
written once.
"""

import re
from functools import cache

from fec.common.files import read_rows
from fec.common.settings import WORDS_CSV


@cache
def _rows_by_list() -> dict[str, tuple]:
    """Every row of words.csv, grouped by list in file order, read once."""
    grouped: dict[str, list] = {}
    for row in read_rows(WORDS_CSV):
        grouped.setdefault(row["list"], []).append(row)
    return {name: tuple(rows) for name, rows in grouped.items()}


def word_rows(name: str) -> tuple:
    """Return the rows of one named list, in file order; a name the file lacks is an error."""
    rows = _rows_by_list().get(name)
    if not rows:
        raise KeyError(f"words.csv has no list named {name}")
    return rows


def ordered_words(name: str) -> tuple:
    """Return the words of one named list, in file order."""
    return tuple(row["word"] for row in word_rows(name))


def words(name: str) -> frozenset:
    """Return the words of one named list."""
    return frozenset(ordered_words(name))


def word_map(name: str) -> dict:
    """Map each word of one named list to what it means, in file order; a word written twice stops the run."""
    found = {}
    for row in word_rows(name):
        if row["word"] in found:
            raise ValueError(f"words.csv list {name} has {row['word']!r} twice: one decision is one row")
        found[row["word"]] = row["means"]
    return found


# The legal forms of a company name (LLC, INC, LLP), longest first, so PLLC is read before LLC and APC before PC.
LEGAL_FORMS = tuple(sorted(ordered_words("legal_forms"), key=lambda form: (-len(form), form)))
# A form that is also a word (CO, PA) proves no company when it stands inside a person's name.
LEGAL_FORMS_NEVER_WORDS = frozenset(LEGAL_FORMS) - words("legal_forms_also_words")
# The form at the end of a name, as it may be written: LLC, L.L.C., "ACME, INC.". CO stays on the name: a name
# the FEC cut short often ends in CO (CHAMBER OF CO), and CO is also Colorado.
_WRITTEN = [r"\.?".join(form) if len(form) <= 4 else form for form in LEGAL_FORMS if form != "CO"]
LEGAL_SUFFIX_RE = re.compile(r",?\s*(?<![A-Z0-9.])(" + "|".join(_WRITTEN) + r")\s*\.?\s*$", re.IGNORECASE)
# A word that makes the text beside a SELF marker a firm: a legal form, or a word such as ASSOCIATES.
FIRM_WORDS = frozenset(LEGAL_FORMS) | words("firm_words")
