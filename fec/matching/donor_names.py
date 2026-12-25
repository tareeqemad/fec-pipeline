"""Give each donor one name shown on every filing."""

import re
from collections import Counter

import pandas as pd

from fec.matching import filed_names
from fec.shared import rules, text_tools, word_lists

_NICKNAME_RE = re.compile(r"\([^()]*\)?")
_SHOWN_COLUMNS = [
    "contributor_last_name",
    "contributor_first_name",
    "contributor_name",
    "_first_name_forms",
    "_name_reviewed",
]
# A first word of two letters may be two initials.
_SHORTEST_FULL_NAME = 3
_PREFIX_INITIALS = word_lists.get_words("surname_prefix_initials")


# Give each donor one name, shown on all their filings.
def name_donors(df: pd.DataFrame, donors: pd.Series, reviewed_names: dict[str, str]) -> None:
    people = df[df["entity_type"].eq("INDIVIDUAL")]
    donor = donors[people.index]
    donor_of = dict(zip(people["sub_id"], donor, strict=True))
    reviewed = rules.map_rules_to_donors(reviewed_names.items(), donor_of, "donor name")
    filed = people[["contributor_last_name", "contributor_first_name"]].groupby(donor).agg(list)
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


# Return one donor's values of the shown columns.
def _name_donor(lasts: list[str], firsts: list[str], reviewed_name: str | None) -> tuple[str, str, str, str, bool]:
    surname, given, forms = choose_donor_name(lasts, firsts)
    if reviewed_name is None:
        return surname, given, f"{surname}, {given}" if given else surname, forms, False
    surname, _, given = reviewed_name.partition(",")
    return surname.strip(), given.strip(), reviewed_name, forms, True


# Return the surname, given name and unlinked first names.
def choose_donor_name(lasts: list[str], firsts: list[str]) -> tuple[str, str, str]:
    surname, initial = _choose_surname(lasts)
    given = [_tidy_given_name(first, surname) for first in firsts]
    shown_name = _choose_given_name(given)
    if initial and initial not in shown_name.split():
        shown_name = f"{shown_name} {initial}".strip()
    return surname, shown_name, _list_unlinked_first_names([_get_first_word(name) for name in given])


# Return the surname the donor files most.
def _choose_surname(lasts: list[str]) -> tuple[str, str]:
    filed = Counter(last for last in lasts if last)
    surname = min(filed, key=lambda last: (-filed[last], last))
    initial, _, rest = surname.partition(" ")
    if not rest or len(initial) != 1 or initial in _PREFIX_INITIALS:
        return surname, ""
    return rest, initial


# Return the form filed most; tie: the longer, then alphabetical.
def _choose_most_filed(filed: Counter[str] | Counter[tuple[str, ...]]) -> str | tuple[str, ...]:
    return min(filed, key=lambda form: (-filed[form], -len(form), form))


# Drop bracketed nicknames and the surname from a given name.
def _tidy_given_name(first: str, surname: str) -> str:
    name = " ".join(_NICKNAME_RE.sub(" ", first).replace(")", " ").split()).strip(" ,-")
    surname_words = surname.split()
    return " ".join(word for word in name.split() if word not in surname_words) or name


# Return the most filed middle names' most filed spelling.
def _choose_given_name(given: list[str]) -> str:
    first = _choose_first_word([_get_first_word(name) for name in given])
    filed = Counter(_replace_first_word(name, first) for name in given if name)
    if not filed:
        return ""
    middles = Counter()
    for spelling, count in filed.items():
        middles[_get_middle_names(spelling)] += count
    chosen = _choose_most_filed(middles)
    return _choose_most_filed(Counter({name: n for name, n in filed.items() if _get_middle_names(name) == chosen}))


# Return the most filed first name, short forms counted.
def _choose_first_word(first_words: list[str]) -> str:
    filed = Counter(word for word in first_words if word)
    named = Counter({word: count for word, count in filed.items() if len(word) > 1}) or filed
    if not named:
        return ""
    counted = Counter(named)
    for word, count in named.items():
        formals = Counter({name: named[name] for name in filed_names.read_short_forms().get(word, ()) if name in named})
        if formals:
            counted[_choose_most_filed(formals)] += count
    return _choose_most_filed(counted)


# Return the first word of a given name.
def _get_first_word(name: str) -> str:
    return next(iter(text_tools.WORD_TOKEN_RE.findall(name)), "")


# Replace the filed first name with the chosen one.
def _replace_first_word(name: str, first: str) -> str:
    filed = _get_first_word(name)
    is_its_initial = len(first) >= _SHORTEST_FULL_NAME and first.startswith(filed)
    if name.startswith(filed) and (len(filed) > 1 or is_its_initial):
        return first + name[len(filed) :]
    return name


# Return the words after the first, without initials.
def _get_middle_names(name: str) -> tuple[str, ...]:
    return tuple(sorted(word for word in text_tools.WORD_TOKEN_RE.findall(name)[1:] if len(word) > 1))


# Return first names with counts when two are unlinked.
def _list_unlinked_first_names(first_words: list[str]) -> str:
    named = Counter(word for word in first_words if len(word) > 1)
    if all(filed_names.share_a_full_name(form, other) for form in named for other in named):
        return ""
    return "; ".join(f"{form} {named[form]}" for form in sorted(named, key=lambda form: (-named[form], form)))
