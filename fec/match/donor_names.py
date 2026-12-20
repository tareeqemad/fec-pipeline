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
_VOWEL_PREFIX_INITIALS = common.get_words("surname_prefix_initials_before_a_vowel")
_SURNAME_PREFIX_VOWELS = common.get_words("surname_prefix_vowels")


# Give each donor one name, shown on all their filings.
def name_donors(df: pd.DataFrame, donors: pd.Series, reviewed_names: dict[str, str]) -> None:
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


# Show each hold group under its latest filing's name.
def name_hold_groups(df: pd.DataFrame) -> None:
    held = df[df["identity_status"].eq("held")].sort_values(["contribution_receipt_date", "sub_id"])
    latest = held.drop_duplicates("donor_key", keep="last").set_index("donor_key")
    for column in ("contributor_last_name", "contributor_first_name", "contributor_name"):
        df.loc[held.index, column] = held["donor_key"].map(latest[column])


# Return the name a donor_name row gives each donor.
def _find_reviewed_names(sub_ids: pd.Series, donor: pd.Series, reviewed_names: dict[str, str]) -> dict[str, str]:
    donor_of = dict(zip(sub_ids, donor, strict=True))
    unused = sorted(set(reviewed_names) - set(donor_of))
    if unused:
        logger.warning("%s donor name rules found no filing: %s", len(unused), ", ".join(unused[:5]))
    return {donor_of[sub_id]: name for sub_id, name in reviewed_names.items() if sub_id in donor_of}


# Return one donor's values of the shown columns.
def _name_donor(lasts: list[str], firsts: list[str], reviewed_name: str | None) -> tuple:
    surname, given, forms = choose_donor_name(lasts, firsts)
    if reviewed_name is None:
        return surname, given, f"{surname}, {given}" if given else surname, forms, False
    surname, _, given = reviewed_name.partition(",")
    return surname.strip(), given.strip(), reviewed_name, forms, True


# Return the surname, given name and unlinked first names.
def choose_donor_name(lasts: list[str], firsts: list[str]) -> tuple[str, str, str]:
    surname, initial = _choose_surname(lasts, firsts)
    surname_words = surname.split()
    own = {token for last in lasts for token in _split_tokens(last)}
    asides = {token for first in firsts for inner in re.findall(r"\(([^()]*)", first) for token in _split_tokens(inner)}
    given = [" ".join(word for word in first.split() if word not in surname_words) or first for first in firsts]
    shown_name = _choose_given_name(given, own | asides, asides)
    if initial and initial not in _split_tokens(shown_name):
        shown_name = f"{shown_name} {initial}".strip()
    return surname, shown_name, list_unlinked_first_names([_get_first_word(name) for name in given])


# Choose the fullest spelling from the most filed group.
def _choose_given_name(given: list[str], excluded: set, asides: set) -> str:
    groups = _group_given_names(given, excluded)
    if len(groups) <= 1:
        return _choose_fullest_spelling([name for name in given if name], asides)
    filed = Counter()
    for positions in groups.values():
        spellings = [given[position] for position in positions]
        filed[_choose_fullest_spelling(spellings, asides)] += len(positions)
    return _choose_most_filed(filed, filed)


# Return the surname the donor files most.
def _choose_surname(lasts: list[str], firsts: list[str]) -> tuple[str, str]:
    filed = Counter(last for last in lasts if last)
    roots = Counter()
    for variant, count in filed.items():
        roots[_find_surname_root(variant, lasts, firsts, filed)] += count
    surname = min(roots, key=lambda root: (-roots[root], root))
    initial, _, rest = surname.partition(" ")
    if not rest or len(initial) != 1 or initial in _PREFIX_INITIALS:
        return surname, ""
    if initial in _VOWEL_PREFIX_INITIALS and rest[0] in _SURNAME_PREFIX_VOWELS:
        return surname, ""
    return rest, initial


# Return the surname a filed surname variant belongs to.
def _find_surname_root(variant: str, lasts: list[str], firsts: list[str], filed: Counter) -> str:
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


# Return the letter-and-digit words of a text.
def _split_tokens(text: str) -> list:
    return common.WORD_TOKEN_RE.findall(text.upper())


# Group the given names by initial and other words.
def _group_given_names(given: list[str], excluded: set) -> dict:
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


# Fold abbreviated groups into fuller forms when supported.
def _combine_abbreviations(groups: dict, words: list[list[str]]) -> None:
    first_words = [tokens[0] if tokens else "" for tokens in words]
    for key in sorted(groups, key=lambda group_key: len(group_key[1])):
        initials = {token for position in groups[key] for token in words[position][1:] if len(token) == 1}
        candidates = [other for other in groups if other[0] == key[0] and key[1] < other[1]]
        if initials:
            fuller = [other for other in candidates if all(word[0] in initials for word in other[1] - key[1])]
        else:
            fuller = _find_fuller_form(key, candidates, groups, first_words)
        if fuller:
            groups[max(fuller, key=lambda group_key: len(groups[group_key]))] += groups.pop(key)


# Return the one fuller form the donor files often.
def _find_fuller_form(key: tuple, candidates: list, groups: dict, first_words: list[str]) -> list:
    own_first_words = {first_words[position] for position in groups[key]}
    other_first_words = set(first_words) - own_first_words
    fuller = [other for other in candidates if any(first_words[i] in own_first_words for i in groups[other])]
    if len(fuller) != 1:
        return []
    added_words = fuller[0][1] - key[1]
    filed_often = len(groups[fuller[0]]) > _FILED_ONCE_OR_TWICE
    names_another = bool(added_words & other_first_words)
    return fuller if filed_often and not names_another else []


# Return the fullest words, then the spelling filed most.
def _choose_fullest_spelling(spellings: list[str], asides: set) -> str:
    if not spellings:
        return ""
    first = _choose_first_word([_get_first_word(name) for name in spellings])
    filed = Counter(_replace_first_word(name, first) for name in spellings)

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


# Return the most filed first name, short forms counted.
def _choose_first_word(first_words: list[str]) -> str:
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


# Return the form filed most; tie: the longer, then alphabetical.
def _choose_most_filed(forms: Iterable[str], counts: Counter) -> str:
    return min(forms, key=lambda form: (-counts[form], -len(form), form))


# Return the first word of a given name, asides apart.
def _get_first_word(spelling: str) -> str:
    name_words = _split_tokens(_strip_asides(spelling))
    return name_words[0] if name_words else ""


# Drop the bracketed asides of a given name.
def _strip_asides(first: str) -> str:
    return " ".join(_ASIDE_RE.sub(" ", first).replace(")", " ").split()).strip(" ,-")


# Return the spelling with its first word replaced, initials aside.
def _replace_first_word(spelling: str, first: str) -> str:
    old = _get_first_word(spelling)
    return first + spelling[len(old) :] if len(old) > 1 and spelling.startswith(old) else spelling


# Drop words of a given name that repeat asides.
def _drop_repeated_asides(spelling: str, asides: set) -> str:
    first, *rest = _strip_asides(spelling).split() or [""]
    kept = [first]
    for word in rest:
        tokens = _split_tokens(word)
        if not tokens or not set(tokens) <= asides:
            kept.append(word)
    return " ".join(kept)


# Return first names with counts when two are unlinked.
def list_unlinked_first_names(first_words: list[str]) -> str:
    named = Counter(word for word in first_words if len(word) > 1)
    if all(proof.share_a_full_name(form, other) for form in named for other in named):
        return ""
    return "; ".join(f"{form} {named[form]}" for form in sorted(named, key=lambda form: (-named[form], form)))
