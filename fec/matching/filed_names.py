"""Read a filed name as matching compares it."""

from collections import defaultdict
from functools import cache
from typing import NamedTuple

from fec.shared import text_tools, word_lists

_GENERATION_SUFFIXES = word_lists.get_words("generation_suffixes")


# A filed name read once, as matching compares it.
class FiledName(NamedTuple):
    key: str
    first: str
    middle: str


# Read a name's key, first name and middle name.
@cache
def read_name_parts(name: str) -> FiledName:
    name = name.strip().upper()
    last, comma, given = name.partition(",")
    if not comma:
        return FiledName(name, "", "")
    last = " ".join(word for word in last.split() if word not in _GENERATION_SUFFIXES).replace("'", "")
    given_names = [word for word in given.split() if word not in _GENERATION_SUFFIXES and not word.startswith("(")]
    first, middle, *_ = [*given_names, "", ""]
    return FiledName(f"{last}|{first}", first, middle)


# Return the generation suffix a name states, or empty.
def read_generation_suffix(name: str) -> str:
    sides = [text_tools.WORD_TOKEN_RE.findall(side) for side in name.upper().split(",", 1)]
    suffixes = {words[-1] for words in sides if words} & _GENERATION_SUFFIXES
    return suffixes.pop() if len(suffixes) == 1 else ""


# Say whether two first names share a full name.
def share_a_full_name(first_a: str, first_b: str) -> bool:
    full_names = _read_full_names()
    return bool(({first_a} | full_names.get(first_a, set())) & ({first_b} | full_names.get(first_b, set())))


# Return the full names and other spellings of each name.
@cache
def _read_full_names() -> dict[str, set[str]]:
    full_names = {word: set(names) for word, names in read_short_forms().items()}
    for spelling, other in _read_spelling_pairs():
        full_names.setdefault(spelling, set()).add(other)
    return full_names


# Return the full names each short form stands for.
@cache
def read_short_forms() -> dict[str, set[str]]:
    short_forms = defaultdict(set)
    for row in word_lists.get_word_rows("nicknames"):
        short_forms[row["word"]].add(row["means"])
    for full_names in short_forms.values():
        for pair in _read_spelling_pairs():
            if full_names & set(pair):
                full_names.update(pair)
    return dict(short_forms)


# Return the first names that are two spellings of one.
def _read_spelling_pairs() -> list[tuple[str, str]]:
    return [(row["word"], row["means"]) for row in word_lists.get_word_rows("first_name_spellings")]
