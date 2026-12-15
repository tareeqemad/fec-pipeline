"""Read the plain-text rule tables kept as CSV files."""

from functools import cache
from pathlib import Path

from fec.common.files import read_rows
from fec.common.settings import DATA_DIR

# Built-in spellings and word lists; reviewed decisions stay in data/rules.
CONFIG_DIR = DATA_DIR / "config"


def read_map(path: Path) -> dict:
    """First column to second, in file order; a key written twice stops the run, naming the file and the key."""
    rows = read_rows(path)
    if not rows:
        return {}
    key, value = list(rows[0])[:2]
    found = {}
    for row in rows:
        if row[key] in found:
            raise ValueError(f"{path.name} has {row[key]!r} twice: one decision is one row")
        found[row[key]] = row[value]
    return found


@cache
def word_list_rows() -> tuple:
    """Every row of word_lists.csv (list, word, note), read once."""
    return tuple(read_rows(CONFIG_DIR / "word_lists.csv"))


@cache
def ordered_words(name: str) -> tuple:
    """One named word list from word_lists.csv, in file order; a name the file lacks is an error."""
    found = tuple(row["word"] for row in word_list_rows() if row["list"] == name)
    if not found:
        raise KeyError(f"word_lists.csv has no list named {name}")
    return found


def words(name: str) -> frozenset:
    """One named word list from word_lists.csv."""
    return frozenset(ordered_words(name))
