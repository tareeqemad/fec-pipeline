"""Company names: the reviewed rules file decides; code tidies punctuation and lists what a person should read."""

import re
from itertools import combinations

import pandas as pd
from rapidfuzz.distance import OSA

from fec.common.files import read_rows
from fec.common.settings import EMPLOYER_NAME_RULES_CSV
from fec.vocabulary.legal_forms import LEGAL_FORMS
from fec.vocabulary.tables import ordered_words


def employer_rule_key(name: object) -> str:
    """Normalise formatting only: keep words, their order, and legal forms."""
    if not isinstance(name, str):
        return ""
    name = name.upper().replace("&", " AND ")
    return " ".join(name.replace(",", " ").replace(".", "").split())


def company_spelling_key(name: object) -> str:
    """Return the name without a leading THE and a closing legal form; spellings sharing it may be one company."""
    parts = employer_rule_key(name).split()
    if len(parts) > 1 and parts[0] == "THE":
        parts = parts[1:]
    while len(parts) > 1 and parts[-1] in LEGAL_FORMS:
        parts.pop()
    return " ".join(parts)


# An & that is not glued between two letters or digits: the one in "A & B", not the one in S&P.
_LOOSE_AMPERSAND_RE = re.compile(r"(?<![A-Z0-9])&|&(?![A-Z0-9])")
# A dot that does not start a web ending: the ones in "L.L.C.", not the one in AMAZON.COM.
_PLAIN_DOT_RE = re.compile(r"\.(?!(?:" + "|".join(ordered_words("web_endings")) + r")\b)")


def _tidy_employer_name(name: str, keep_glued_ampersand: bool = False) -> str:
    """Tidy punctuation only: & becomes AND, commas become spaces, plain dots go; the words stay."""
    text = name.upper()
    # A reviewed name keeps a glued & as the reviewer wrote it (S&P GLOBAL); a filed name never does.
    text = _LOOSE_AMPERSAND_RE.sub(" AND ", text) if keep_glued_ampersand else text.replace("&", " AND ")
    text = _PLAIN_DOT_RE.sub("", text.replace(",", " "))
    return " ".join(text.split())


def _read_company_rule(number: int, row: dict[str, str]) -> tuple[str, str, str, str]:
    variant, canonical = ((row.get(column) or "").strip().upper() for column in ("variant", "canonical"))
    source, anchor = ((row.get(column) or "").strip() for column in ("source", "anchor_sub_id"))
    action = (row.get("action") or "rename").strip()
    if not variant or not canonical or not source or action not in ("rename", "spelling", "apart"):
        raise ValueError(f"Invalid employer rule on row {number}")
    return variant, canonical, anchor, action


def read_company_name_rules(with_spellings: bool = True) -> tuple[dict[str, str], list[tuple[str, str, str]]]:
    """Read variant -> canonical rules; a "spelling" row joins spellings but, unlike "rename", proves no company.

    A row with anchor_sub_id holds only for the donor of that filing, in all of that donor's filings. An "apart"
    row joins nothing and is read by read_names_kept_apart.
    """
    aliases, scoped = {}, []
    for number, row in enumerate(read_rows(EMPLOYER_NAME_RULES_CSV), start=2):
        variant, canonical, anchor, action = _read_company_rule(number, row)
        if action == "apart" or (action == "spelling" and not with_spellings):
            continue
        if anchor:
            scoped.append((anchor, employer_rule_key(variant), canonical))
            continue
        if variant in aliases and aliases[variant] != canonical:
            raise ValueError(f"Conflicting employer rule on row {number}")
        aliases[variant] = canonical
    return aliases, scoped


def read_names_kept_apart() -> tuple[set[frozenset[str]], list[tuple[str, frozenset[str]]]]:
    """Read the "apart" rows: two names a person read and found not to be one company.

    The first value holds the pairs kept apart for every donor, the second (anchor filing, pair) for one donor.
    """
    for_everyone, for_one_donor = set(), []
    for number, row in enumerate(read_rows(EMPLOYER_NAME_RULES_CSV), start=2):
        variant, canonical, anchor, action = _read_company_rule(number, row)
        if action != "apart":
            continue
        pair = frozenset((employer_rule_key(variant), employer_rule_key(canonical)))
        if len(pair) != 2:
            raise ValueError(f"An apart rule needs two different names on row {number}")
        if anchor:
            for_one_donor.append((anchor, pair))
        else:
            for_everyone.add(pair)
    return for_everyone, for_one_donor


def _resolve_chains(synonyms: dict[str, str]) -> None:
    for variant, first_target in synonyms.items():
        seen = {variant}
        target = first_target
        while target in synonyms and synonyms[target] != target:
            if target in seen:
                raise ValueError(f"Cycle in employer rules: {variant}")
            seen.add(target)
            target = synonyms[target]
        synonyms[variant] = target


def _build_aliases(synonyms: dict[str, str]) -> dict[str, str]:
    aliases = {}
    for variant, canonical in synonyms.items():
        tidy = _tidy_employer_name(canonical, keep_glued_ampersand=True)
        for name in (variant, canonical):
            key = employer_rule_key(name)
            if key in aliases and aliases[key] != tidy:
                raise ValueError(f"Conflicting company spellings in employer rules: {name}")
            aliases[key] = tidy
    return aliases


_SYNONYMS, _SCOPED_RULES = read_company_name_rules()
# Resolve explicit chains; a spelling cannot acquire two meanings globally.
_resolve_chains(_SYNONYMS)
_ALIASES = _build_aliases(_SYNONYMS)
APART_FOR_EVERYONE, _APART_FOR_ONE_DONOR = read_names_kept_apart()
for _pair in APART_FOR_EVERYONE:
    # One row says the two are one company and another says they are not: a person must settle it.
    if len({_ALIASES.get(_name, _name) for _name in _pair}) == 1:
        raise ValueError(f"Employer rules both join and keep apart: {sorted(_pair)}")


def documented_employer_name(name: object) -> str | None:
    """Return the reviewed name for a company spelling, or None if the rules do not list it."""
    return _ALIASES.get(employer_rule_key(name))


def _donor_of_confirmed_filings(df: pd.DataFrame) -> dict[str, str]:
    confirmed = df["entity_type"].eq("INDIVIDUAL") & df["identity_status"].eq("confirmed")
    return dict(zip(df.loc[confirmed, "sub_id"].astype(str), df.loc[confirmed, "donor_key"], strict=True))


def _follow_donor_rules(donor: str, name: str, rules: dict[tuple[str, str], str]) -> str:
    seen = set()
    while (donor, employer_rule_key(name)) in rules:
        if name in seen:
            raise ValueError(f"Cycle in the employer rules of one donor: {name}")
        seen.add(name)
        next_name = rules[(donor, employer_rule_key(name))]
        if next_name == name:
            break
        name = next_name
    return name


def _scoped_employer_rules(df: pd.DataFrame) -> dict:
    # Resolve evidence to its current donor; never match by company.
    anchors = _donor_of_confirmed_filings(df)
    rules = {}
    for anchor, variant, canonical in _SCOPED_RULES:
        donor = anchors.get(anchor)
        if not donor:
            continue
        name = reviewed_employer_name(canonical)
        key = (str(donor), variant)
        if key in rules and rules[key] != name:
            raise ValueError(f"Conflicting employer rules for evidence filing {anchor}")
        rules[key] = name
    # One donor's rows follow each other: YS YECH -> YS TECH -> YS TECH USA.
    return {key: _follow_donor_rules(key[0], name, rules) for key, name in rules.items()}


def _find_scoped_name(key: str, donor_key: str, scoped: dict[tuple[str, str], str]) -> str | None:
    for spelling in (key, employer_rule_key(_ALIASES.get(key, key))):
        target = scoped.get((str(donor_key), spelling))
        if target:
            return target
    return None


def reviewed_employer_name(name: object, donor_key: str = "", scoped: dict | None = None) -> str:
    """Return the reviewed spelling of an employer name; a rule for this donor wins."""
    if not isinstance(name, str):
        return ""
    key = employer_rule_key(name)
    if scoped:
        target = _find_scoped_name(key, donor_key, scoped)
        if target:
            return target
    if key in _ALIASES:
        return _ALIASES[key]
    return _tidy_employer_name(name)


def canonicalize_current_employers(df: pd.DataFrame) -> int:
    """Apply the reviewed names to the current employer; never fill a missing one, never choose between two names."""
    scoped = _scoped_employer_rules(df)
    values = df.loc[df["entity_type"].eq("INDIVIDUAL") & df["contributor_employer"].notna(), "contributor_employer"]
    rows = values.index
    donors = df.loc[rows, "donor_key"].fillna("").astype(str)
    confirmed = df.loc[rows, "identity_status"].eq("confirmed")
    filings = zip(values, donors, confirmed, strict=True)
    names = [reviewed_employer_name(text, donor, scoped if known else None) for text, donor, known in filings]
    names = pd.Series(names, index=rows, dtype=object)
    different = names.ne(values)
    df.loc[rows[different], "contributor_employer"] = names[different]
    return int(different.sum()) + _name_short_employers(df, scoped)


def _name_short_employers(df: pd.DataFrame, scoped: dict) -> int:
    """Give a short employer kept aside (NM) the name a reviewed rule of this donor gives it; the others stay empty."""
    if "_short_employer" not in df.columns:
        return 0
    aside = df["_short_employer"].dropna()
    aside = aside[
        df.loc[aside.index, "contributor_employer"].isna() & df.loc[aside.index, "identity_status"].eq("confirmed")
    ]
    donors = df.loc[aside.index, "donor_key"].astype(str)
    names = pd.Series(
        [scoped.get((donor, employer_rule_key(text))) for text, donor in zip(aside, donors, strict=True)],
        index=aside.index,
        dtype=object,
    ).dropna()
    df.loc[names.index, "contributor_employer"] = names
    return len(names)


def _is_slip(one: str, two: str) -> bool:
    """Tell whether two company names are a typing slip apart: the spacing, or one letter (two in a long name)."""
    # A number is never a slip: STORE 12 and STORE 13 are two stores.
    if re.sub(r"\D", "", one) != re.sub(r"\D", "", two):
        return False
    if one.replace(" ", "") == two.replace(" ", ""):
        return True
    # Measured on the filings of 2026-11-29: 58 pairs of one donor at these lengths, each read, each one company.
    shorter = min(len(one), len(two))
    return shorter >= 7 and OSA.distance(one, two) <= (2 if shorter >= 12 else 1)


def _employers_of_confirmed_donors(df: pd.DataFrame) -> pd.DataFrame:
    known = df["entity_type"].eq("INDIVIDUAL") & df["identity_status"].eq("confirmed")
    return df.loc[known & df["contributor_employer"].notna(), ["donor_key", "contributor_employer"]].astype(str)


def _what_parts(key: str, other: str) -> str:
    """Say what parts two company names of one donor that may be one company, or "" when nothing ties them."""
    if key == other:
        return "legal form"
    if _is_slip(key, other):
        return "slip"
    shorter, longer = sorted((key, other), key=len)
    if longer.startswith(shorter + " "):
        return "shorter name"
    return ""


def _donors_names_kept_apart(df: pd.DataFrame) -> set[tuple[str, frozenset[str]]]:
    anchors = _donor_of_confirmed_filings(df)
    return {(str(anchors[anchor]), pair) for anchor, pair in _APART_FOR_ONE_DONOR if anchor in anchors}


def own_spelling_pairs(df: pd.DataFrame) -> list[tuple[str, str, int, str, int, str]]:
    """Find two employer names of one confirmed donor that may be one company and that no reviewed row settles.

    Each pair is (donor, name, its filings, other name, its filings, what parts them): "legal form" when only THE
    or a legal form does, "slip" when a typing slip does, "shorter name" when one name starts with all the words
    of the other. The name filed more comes first. Code joins none of them: the same text can be one firm written
    short, a unit of it, a firm renamed, or another firm (docs/decisions.md, 2026-12-14). A reviewed row decides.
    """
    counts = _employers_of_confirmed_donors(df).value_counts()
    several = counts.groupby(level="donor_key").transform("size") > 1
    kept_apart = _donors_names_kept_apart(df)
    pairs = []
    for donor, names in counts[several].groupby(level="donor_key"):
        filed = names.droplevel("donor_key")
        keys = {name: company_spelling_key(name) for name in filed.index}
        for more, less in combinations(filed.index, 2):
            names_read = frozenset((employer_rule_key(more), employer_rule_key(less)))
            if names_read in APART_FOR_EVERYONE or (donor, names_read) in kept_apart:
                continue
            apart = _what_parts(keys[more], keys[less])
            if apart:
                pairs.append((donor, more, int(filed[more]), less, int(filed[less]), apart))
    return pairs
