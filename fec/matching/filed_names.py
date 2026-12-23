"""Read a filed name as matching compares it."""

from collections import defaultdict
from functools import cache
from typing import NamedTuple

from fec.shared import text_tools, word_lists

GENERATION_SUFFIXES = word_lists.get_words("generation_suffixes")
NAME_SUFFIXES = GENERATION_SUFFIXES | word_lists.get_words("credential_suffixes")


# A filed name read once, as matching compares it.
class FiledName(NamedTuple):
    key: str
    first: str
    middle: str
    words: frozenset


# Read a name's key, parts and words.
@cache
def read_name_parts(name: str) -> FiledName:
    name = name.strip().upper()
    last, comma, given = name.partition(",")
    words = frozenset(text_tools.WORD_TOKEN_RE.findall(name)) - NAME_SUFFIXES
    if not comma:
        return FiledName(name, "", "", words)
    last = " ".join(word for word in last.split() if word not in NAME_SUFFIXES).replace("'", "").strip()
    given_words = [word for word in given.split() if word not in NAME_SUFFIXES]
    first = given_words[0] if given_words else ""
    middle_words = [word for word in given_words if not word.startswith("(")]
    middle = middle_words[1] if len(middle_words) > 1 else ""
    return FiledName(f"{last}|{first}", first, middle, words)


# Return the generation suffix a name states, or empty.
def read_generation_suffix(name: str) -> str:
    sides = [text_tools.WORD_TOKEN_RE.findall(side) for side in name.upper().split(",", 1)]
    suffixes = {words[-1] for words in sides if words} & GENERATION_SUFFIXES
    return suffixes.pop() if len(suffixes) == 1 else ""


# Say whether two first names share a full name.
def share_a_full_name(first_a: str, first_b: str) -> bool:
    full_names = read_full_names()
    return bool(({first_a} | full_names.get(first_a, set())) & ({first_b} | full_names.get(first_b, set())))


# Return the full names and other spellings of each name.
@cache
def read_full_names() -> dict[str, set]:
    full_names = {word: set(names) for word, names in read_short_forms().items()}
    for spelling, other in _read_spelling_pairs():
        full_names.setdefault(spelling, set()).add(other)
    return full_names


# Return the full names each short form stands for.
@cache
def read_short_forms() -> dict[str, set]:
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
