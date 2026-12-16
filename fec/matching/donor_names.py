"""One name per donor.

The surname is the one the donor files most. A given name is shown in its fullest spelling (MATTHEW over MATT),
slips aside: a rare one-letter slip (ZIPORAH beside 87 ZIPORA), or a spelling that no other donor files and that
only adds stray letters inside one this donor files more often (BASAHEVA beside 29 BASHEVA). MARTIN beside MARTY
is a name, and ELIHU beside ELIE a fuller one. A middle or maiden name the donor
files often is shown on all their filings (JOHN beside JOHN KALB); one filed once or twice waits for a reviewed
donor_name row, which also decides between two forms of a name (JOEL and YOEL). Another given name under the same
donor (a spouse on a joint account) keeps its own.
"""

import re
from collections import Counter, defaultdict

import pandas as pd
from rapidfuzz.distance import OSA

from fec.common.log import get_logger
from fec.common.text import WORD_TOKEN_RE, upper_text
from fec.common.words import words
from fec.matching.name_compare import FULL_NAMES

logger = get_logger(__name__)
_ASIDE = re.compile(r"\([^()]*\)?")
# The same count that makes a first name rare in name_donors.
_FILED_ONCE_OR_TWICE = 2
# One letter before the surname that is part of it: O NEIL, D ANGELO; L only before a vowel or H (L ESPERANCE).
_PREFIX_INITIALS = words("surname_prefix_initials")
_PREFIX_INITIALS_BEFORE_A_VOWEL = words("surname_prefix_initials_before_a_vowel")


def _split_tokens(text: str) -> list:
    return WORD_TOKEN_RE.findall(text.upper())


def _strip_asides(first: str) -> str:
    text = " ".join(_ASIDE.sub(" ", first).replace(")", " ").split()).strip(" ,-")
    return re.sub(r"(?<=[A-Z]{3})\.+$", "", text)  # JOHN.


def _find_surname_root(variant: str, lasts: list[str], firsts: list[str], filed: Counter) -> str:
    # KARNEY GUREN beside GUREN: the same surname when the donor files KARNEY as a given name
    given = {
        token for last, first in zip(lasts, firsts, strict=True) if last != variant for token in _split_tokens(first)
    }
    for shorter in sorted(filed, key=len):
        head = variant[: -len(shorter)]
        ends_with_shorter = shorter != variant and variant.endswith(shorter) and head[-1:] in (" ", ".")
        head_tokens = _split_tokens(head)
        if ends_with_shorter and head_tokens and all(len(token) == 1 or token in given for token in head_tokens):
            return _find_surname_root(shorter, lasts, firsts, filed)
    return variant


def _choose_surname(lasts: list[str], firsts: list[str]) -> tuple[str, str]:
    filed = Counter(last for last in lasts if last)
    roots = Counter()
    for variant, count in filed.items():
        roots[_find_surname_root(variant, lasts, firsts, filed)] += count
    surname = min(roots, key=lambda root: (-roots[root], root))
    initial, _, rest = surname.partition(" ")
    if (
        rest
        and len(initial) == 1
        and not (
            initial[0] in _PREFIX_INITIALS or (initial[0] in _PREFIX_INITIALS_BEFORE_A_VOWEL and rest[0] in "AEIOUH")
        )
    ):
        return rest.strip(), initial
    return surname, ""


def _drop_repeated_asides(spelling: str, asides: set) -> str:
    first, *rest = _strip_asides(spelling).split() or [""]
    kept_words = (word for word in rest if not set(_split_tokens(word)) <= asides or not _split_tokens(word))
    return " ".join([first, *kept_words])


def _is_slip_of(word: str, other: str, filed: Counter, rare: frozenset, everywhere: Counter) -> bool:
    """Tell whether a given name is a slip of one filed more often, not a name or a fuller spelling of it."""
    if filed[other] <= filed[word]:
        return False
    distance = OSA.distance(word, other)
    only_this_donor = everywhere[word] <= filed[word]
    # A name hardly anyone files: one letter away, or the other name with two letters after it (ALANAN, ALAN).
    if word in rare and (distance == 1 or (distance == 2 and word.startswith(other))):
        return True
    return distance <= 2 and only_this_donor and _adds_stray_letters(word, other)


def _adds_stray_letters(word: str, other: str) -> bool:
    """Tell whether a spelling is another with letters added inside it, not at its end (BASAHEVA, BASHEVA)."""
    letters = iter(word)
    return len(word) > len(other) and not word.startswith(other) and all(letter in letters for letter in other)


def _choose_fullest_spelling(spellings: list[str], asides: set, rare: frozenset, everywhere: Counter) -> str | None:
    if not spellings:
        return None
    words = Counter(_split_tokens(spelling)[0] for spelling in spellings)
    slips = {
        word
        for word in words
        if len(word) >= 4 and any(_is_slip_of(word, other, words, rare, everywhere) for other in words)
    }
    kept = [spelling for spelling in spellings if _split_tokens(spelling)[0] not in slips] or spellings
    filed = Counter(kept)

    rank = {}
    for spelling in filed:
        plain = _drop_repeated_asides(spelling, asides)
        rank[spelling] = (
            len("".join(_split_tokens(plain))),
            plain == spelling,
            len(spelling) if plain == spelling else 0,
            filed[spelling],
            -kept.index(spelling),
        )
    best = max(rank, key=rank.get)
    plain_best = _drop_repeated_asides(best, asides)
    balanced_aside = "(" in best and _strip_asides(best) == plain_best and best.count("(") == best.count(")")
    if plain_best == best or balanced_aside:
        return best
    return plain_best


def _group_given_names(given: list[str], own: set, asides: set) -> dict:
    groups = defaultdict(list)
    for position, first in enumerate(given):
        tokens = _split_tokens(first)
        if not tokens:
            continue
        others = frozenset(token for token in tokens[1:] if len(token) > 1 and token not in own and token not in asides)
        initial = min(FULL_NAMES.get(tokens[0], {tokens[0]}))[0]
        groups[(initial, others)].append(position)
    first_words = [(_split_tokens(first) or [""])[0] for first in given]
    for key in sorted(groups, key=lambda group_key: len(group_key[1])):
        initials = {
            token for position in groups[key] for token in _split_tokens(given[position])[1:] if len(token) == 1
        }
        # P R beside P RICHARD: initials that a fuller filing spells out are the same name
        fuller = [
            other
            for other in groups
            if other[0] == key[0] and key[1] < other[1] and all(word[0] in initials for word in other[1] - key[1])
        ]
        if not fuller and not initials:
            fuller = _fuller_form_filed_often(key, groups, first_words)
        if fuller:
            groups[max(fuller, key=lambda group_key: len(groups[group_key]))] += groups.pop(key)
    return groups


def _fuller_form_filed_often(key: tuple, groups: dict, first_words: list[str]) -> list:
    """Return the one fuller form of a given name that the donor files often: JOHN beside JOHN KALB.

    A fuller form filed once or twice can be a slip or a filing that names a second person, and two fuller forms
    (EILEEN GLASSEE, EILEEN GLASSER) do not say which is right: a reviewed donor_name row decides those.
    """
    own_first_words = {first_words[position] for position in groups[key]}
    other_first_words = set(first_words) - own_first_words
    fuller = [
        other
        for other in groups
        if other[0] == key[0]
        and key[1] < other[1]
        and own_first_words & {first_words[position] for position in groups[other]}
    ]
    if len(fuller) != 1:
        return []
    added_words = fuller[0][1] - key[1]
    filed_often = len(groups[fuller[0]]) > _FILED_ONCE_OR_TWICE
    # MARGERY ARCHIE beside ARCHIE: the added word is a name this donor also files alone.
    names_another = bool(added_words & other_first_words)
    return fuller if filed_often and not names_another else []


def donor_names(lasts: list[str], firsts: list[str], rare: frozenset, everywhere: Counter) -> tuple[str, list]:
    """Return the donor's surname and, for each filing, the given name to show; everywhere counts all donors' names."""
    surname, initial = _choose_surname(lasts, firsts)
    surname_words = surname.split()
    own = {token for last in lasts for token in _split_tokens(last)} | set(surname_words)
    asides = {token for first in firsts for inner in re.findall(r"\(([^()]*)", first) for token in _split_tokens(inner)}
    # the surname typed again in the first-name box is no given name
    given = [" ".join(word for word in first.split() if word not in surname_words) for first in firsts]
    groups = _group_given_names(given, own, asides)
    everyone = _choose_fullest_spelling([name for name in given if name], asides, rare, everywhere)
    shown = [everyone] * len(given)
    if len(groups) > 1:
        for positions in groups.values():
            name = _choose_fullest_spelling([given[position] for position in positions], asides, rare, everywhere)
            for position in positions:
                shown[position] = name
    if initial:
        shown = [
            name if name and initial[0] in _split_tokens(name) else f"{name or ''} {initial}".strip() for name in shown
        ]
    return surname, shown


def name_donors(df: pd.DataFrame, reviewed_names: dict[str, str]) -> None:
    """Give each donor one surname and each of their given names one spelling, or the reviewed name of a donor_name row.

    reviewed_names: a filing of the donor -> the name (LAST, FIRST), shown on every filing of that donor when
    their filings carry two forms of it (JOEL and YOEL).
    """
    people = df[df["entity_type"].eq("INDIVIDUAL")]
    donor_of_filing = dict(zip(people["sub_id"].astype(str), people["donor_key"], strict=True))
    unused = sorted(set(reviewed_names) - set(donor_of_filing))
    if unused:
        logger.warning("WARNING: %s donor name rules found no filing: %s", len(unused), ", ".join(unused[:5]))
    reviewed = {donor_of_filing[sub_id]: name for sub_id, name in reviewed_names.items() if sub_id in donor_of_filing}
    first_names = upper_text(people["contributor_first_name"])
    everywhere = Counter(name_words[0] for name_words in first_names.str.split() if name_words)
    rare = frozenset(word for word, count in everywhere.items() if count <= _FILED_ONCE_OR_TWICE)
    filed_lasts = [value.strip() if isinstance(value, str) else "" for value in people["contributor_last_name"]]
    filed_firsts = [value.strip() if isinstance(value, str) else "" for value in people["contributor_first_name"]]
    # Worked out donor by donor in plain lists, then written to the frame once.
    columns = ["contributor_last_name", "contributor_first_name", "contributor_name"]
    new = {column: people[column].to_numpy(dtype=object, copy=True) for column in columns}
    for donor_key, positions in people.groupby("donor_key").indices.items():
        lasts = [filed_lasts[position] for position in positions]
        if donor_key in reviewed:
            surname, _, given = reviewed[donor_key].partition(",")
            shown = [(surname.strip(), given.strip(), reviewed[donor_key])] * len(positions)
        elif any(lasts):
            surname, given = donor_names(lasts, [filed_firsts[position] for position in positions], rare, everywhere)
            shown = [(surname, name, f"{surname}, {name}" if name else surname) for name in given]
        else:
            continue
        for position, names in zip(positions, shown, strict=True):
            for column, name in zip(columns, names, strict=True):
                new[column][position] = name
    for column in columns:
        df.loc[people.index, column] = new[column]
