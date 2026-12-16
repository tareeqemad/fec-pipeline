"""Store names in normal capitals, as people read them."""

import re

from fec import common

DOTTED_INITIALS_RE = re.compile(r"(?:[A-Z]\.)+[A-Z]?\.?")
ORDINAL_RE = re.compile(
    r"^(\d+)(" + "|".join(sorted(set(common.get_word_map("address_ordinal_ending").values()))) + r")$"
)
CASED_PREFIX_RE = re.compile("(" + "|".join(common.get_ordered_words("cased_name_prefixes")).lower() + ")([a-z])")
APOSTROPHE_PREFIX_RE = re.compile(r"^(" + "|".join(common.get_ordered_words("apostrophe_name_prefixes")) + r")'([a-z])")
SPELLINGS = common.get_word_map("display_names")
SMALL_WORDS = common.get_words("name_small_words")
ACRONYMS = common.get_words("name_acronyms")
# The text columns people read, by table.
CASED_COLUMNS = {
    "donors": ("first_name", "last_name"),
    "addresses": ("street_1", "street_2", "city"),
    "employers": ("name",),
    "donor_employments": ("occupation",),
    "occupation_categories": ("name",),
}


def case_name(name: object) -> object:
    """Write a stored name in normal capitals."""
    if not isinstance(name, str) or not name.strip():
        return name
    cased = []
    for index, word in enumerate(name.split()):
        if index and word.lower() in SMALL_WORDS:
            cased.append(word.lower())
        else:
            cased.append("".join(_write_name_word(part) for part in re.split(r"([-/])", word)))
    return " ".join(cased)


def _write_name_word(word: str) -> str:
    """Write one word with its commas and brackets."""
    head, core, tail = re.fullmatch(r"([(\"]*)(.*?)([,;:)\"]*)", word).groups()
    return head + _case_word(core) + tail


def _case_word(word: str) -> str:
    """Write one word of a name in normal capitals."""
    if word[:1].isdigit():
        return ORDINAL_RE.sub(lambda match: match[1] + match[2].lower(), word)
    spelling = SPELLINGS.get(word.upper())
    if spelling:
        return spelling
    if not word or word in ACRONYMS or DOTTED_INITIALS_RE.fullmatch(word):
        return word
    lower = word.lower()
    prefix = CASED_PREFIX_RE.match(lower)
    if prefix:
        return prefix[1].capitalize() + prefix[2].upper() + lower[prefix.end() :]
    cased = lower[:1].upper() + lower[1:]
    return APOSTROPHE_PREFIX_RE.sub(lambda match: f"{match[1]}'{match[2].upper()}", cased)
