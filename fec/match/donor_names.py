"""Give each donor one name shown on every filing."""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable

import pandas as pd

from fec import common
from fec.match import proof

logger = common.get_logger(__name__)
_ASIDE_RE = re.compile(r"\([^()]*\)?")
_FILED_ONCE_OR_TWICE = 2
_SHOWN_COLUMNS = [
    "contributor_last_name",
    "contributor_first_name",
    "contributor_name",
    "_first_name_forms",
    "_name_reviewed",
]
_PREFIX_INITIALS = common.get_words("surname_prefix_initials")
_PREFIX_INITIALS_BEFORE_A_VOWEL = common.get_words("surname_prefix_initials_before_a_vowel")
_SURNAME_PREFIX_VOWELS = common.get_words("surname_prefix_vowels")


def name_donors(df: pd.DataFrame, donors: pd.Series, reviewed_names: dict[str, str]) -> None:
    """Give each donor one name, shown on all their filings."""
    people = df[df["entity_type"].eq("INDIVIDUAL")]
    donor = donors[people.index]
    reviewed = _find_reviewed_names(people["sub_id"], donor, reviewed_names)
    last, first = common.fill_text(people["contributor_last_name"]), common.fill_text(people["contributor_first_name"])
    filed = pd.DataFrame({"last": last, "first": first}).groupby(donor).agg(list)
    shown = {
        donor_key: _name_donor(lasts, firsts, reviewed.get(donor_key))
        for donor_key, lasts, firsts in filed.itertuples(name=None)
        if any(lasts)
    }
    df["_first_name_forms"], df["_name_reviewed"] = "", False
    named = donor[donor.isin(shown.keys())]
    names = pd.DataFrame([shown[donor_key] for donor_key in named], index=named.index, columns=_SHOWN_COLUMNS)
    for column in _SHOWN_COLUMNS:
        df.loc[named.index, column] = names[column]


def _find_reviewed_names(sub_ids: pd.Series, donor: pd.Series, reviewed_names: dict[str, str]) -> dict[str, str]:
    """Return the name a donor_name row gives each donor."""
    donor_of_filing = dict(zip(sub_ids, donor, strict=True))
    unused = sorted(set(reviewed_names) - set(donor_of_filing))
    if unused:
        logger.warning("%s donor name rules found no filing: %s", len(unused), ", ".join(unused[:5]))
    return {donor_of_filing[sub_id]: name for sub_id, name in reviewed_names.items() if sub_id in donor_of_filing}


def _name_donor(lasts: list[str], firsts: list[str], reviewed_name: str | None) -> tuple:
    """Return one donor's values of the shown columns."""
    surname, given, forms = choose_donor_name(lasts, firsts)
    if reviewed_name is None:
        return surname, given, f"{surname}, {given}" if given else surname, forms, False
    surname, _, given = reviewed_name.partition(",")
    return surname.strip(), given.strip(), reviewed_name, forms, True


def choose_donor_name(lasts: list[str], firsts: list[str]) -> tuple[str, str | None, str]:
    """Return the surname, given name and unlinked first names."""
    surname, initial = _choose_surname(lasts, firsts)
    surname_words = surname.split()
    own = {token for last in lasts for token in _split_tokens(last)} | set(surname_words)
    asides = {token for first in firsts for inner in re.findall(r"\(([^()]*)", first) for token in _split_tokens(inner)}
    given = [" ".join(word for word in first.split() if word not in surname_words) or first for first in firsts]
    first_words = {name: _get_first_word(name) for name in set(given)}
    shown_name = _choose_given_name(given, own, asides, first_words)
    if initial and initial not in _split_tokens(shown_name or ""):
        shown_name = f"{shown_name or ''} {initial}".strip()
    return surname, shown_name, list_unlinked_first_names([first_words[name] for name in given])


def _choose_given_name(given: list[str], own: set, asides: set, first_words: dict[str, str]) -> str | None:
    """Choose the fullest spelling from the most filed group."""
    groups = _group_given_names(given, own | asides)
    if len(groups) <= 1:
        return _choose_fullest_spelling([name for name in given if name], asides, first_words)
    filed = Counter()
    for positions in groups.values():
        spellings = [given[position] for position in positions]
        filed[_choose_fullest_spelling(spellings, asides, first_words)] += len(positions)
    return _choose_most_filed(filed, filed)


def _choose_surname(lasts: list[str], firsts: list[str]) -> tuple[str, str]:
    """Return the surname the donor files most."""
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
            initial[0] in _PREFIX_INITIALS
            or (initial[0] in _PREFIX_INITIALS_BEFORE_A_VOWEL and rest[0] in _SURNAME_PREFIX_VOWELS)
        )
    ):
        return rest, initial
    return surname, ""


def _find_surname_root(variant: str, lasts: list[str], firsts: list[str], filed: Counter) -> str:
    """Return the surname a filed surname variant belongs to."""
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


def _split_tokens(text: str) -> list:
    """Return the letter-and-digit words of a text."""
    return common.WORD_TOKEN_RE.findall(text.upper())


def _group_given_names(given: list[str], excluded: set) -> dict:
    """Group the given names by initial and other words."""
    groups = defaultdict(list)
    words = [_split_tokens(first) for first in given]
    for position, tokens in enumerate(words):
        if not tokens:
            continue
        others = frozenset(token for token in tokens[1:] if len(token) > 1 and token not in excluded)
        initial = min(proof.read_full_names().get(tokens[0], {tokens[0]}))[0]
        groups[(initial, others)].append(position)
    _combine_abbreviations(groups, words)
    return groups


def _combine_abbreviations(groups: dict, words: list[list[str]]) -> None:
    """Fold abbreviated groups into fuller forms when supported."""
    first_words = [tokens[0] if tokens else "" for tokens in words]
    for key in sorted(groups, key=lambda group_key: len(group_key[1])):
        initials = {token for position in groups[key] for token in words[position][1:] if len(token) == 1}
        candidates = [other for other in groups if other[0] == key[0] and key[1] < other[1]]
        if initials:
            fuller = [other for other in candidates if all(word[0] in initials for word in other[1] - key[1])]
        else:
            fuller = _find_fuller_form_filed_often(key, candidates, groups, first_words)
        if fuller:
            groups[max(fuller, key=lambda group_key: len(groups[group_key]))] += groups.pop(key)


def _find_fuller_form_filed_often(key: tuple, candidates: list, groups: dict, first_words: list[str]) -> list:
    """Return the one fuller form the donor files often."""
    own_first_words = {first_words[position] for position in groups[key]}
    other_first_words = set(first_words) - own_first_words
    fuller = [other for other in candidates if any(first_words[i] in own_first_words for i in groups[other])]
    if len(fuller) != 1:
        return []
    added_words = fuller[0][1] - key[1]
    filed_often = len(groups[fuller[0]]) > _FILED_ONCE_OR_TWICE
    names_another = bool(added_words & other_first_words)
    return fuller if filed_often and not names_another else []


def _choose_fullest_spelling(spellings: list[str], asides: set, first_words: dict[str, str]) -> str | None:
    """Return the fullest words, then the spelling filed most."""
    if not spellings:
        return None
    first = _choose_first_word([first_words[name] for name in spellings])
    filed = Counter(_replace_first_word(name, first_words[name], first) for name in spellings)

    rank = {}
    for spelling in filed:
        plain = _drop_repeated_asides(spelling, asides)
        rank[spelling] = (
            len("".join(token for token in _split_tokens(plain) if len(token) > 1)),
            filed[spelling],
            plain == spelling,
            len(spelling) if plain == spelling else 0,
        )
    best = max(rank, key=rank.get)
    plain_best = _drop_repeated_asides(best, asides)
    balanced_aside = "(" in best and _strip_asides(best) == plain_best and best.count("(") == best.count(")")
    return best if balanced_aside else plain_best


def _choose_first_word(first_words: list[str]) -> str:
    """Return the most filed first name, short forms counted."""
    filed = Counter(word for word in first_words if word)
    if not filed:
        return ""
    named = Counter({word: count for word, count in filed.items() if len(word) > 1}) or filed
    counted = Counter(named)
    for word, count in named.items():
        formals = [formal for formal in proof.read_short_forms().get(word, ()) if formal in named]
        if formals:
            counted[_choose_most_filed(formals, named)] += count
    return _choose_most_filed(counted, counted)


def _choose_most_filed(forms: Iterable[str], counts: Counter) -> str:
    """Return the form filed most; tie: the longer, then alphabetical."""
    return min(forms, key=lambda form: (-counts[form], -len(form), form))


def _get_first_word(spelling: str) -> str:
    """Return the first word of a given name, asides apart."""
    name_words = _split_tokens(_strip_asides(spelling))
    return name_words[0] if name_words else ""


def _strip_asides(first: str) -> str:
    """Drop the bracketed asides of a given name."""
    return " ".join(_ASIDE_RE.sub(" ", first).replace(")", " ").split()).strip(" ,-")


def _replace_first_word(spelling: str, old: str, first: str) -> str:
    """Return the spelling with its first word replaced, initials aside."""
    return first + spelling[len(old) :] if first and len(old) > 1 and spelling.startswith(old) else spelling


def _drop_repeated_asides(spelling: str, asides: set) -> str:
    """Drop words of a given name that repeat asides."""
    first, *rest = _strip_asides(spelling).split() or [""]
    kept = [first]
    for word in rest:
        tokens = _split_tokens(word)
        if not tokens or not set(tokens) <= asides:
            kept.append(word)
    return " ".join(kept)


def list_unlinked_first_names(first_words: list[str]) -> str:
    """Return first names with counts when two are unlinked."""
    named = Counter(word for word in first_words if len(word) > 1)
    if all(proof.share_a_full_name(form, other) for form in named for other in named):
        return ""
    return "; ".join(f"{form} {named[form]}" for form in sorted(named, key=lambda form: (-named[form], form)))
