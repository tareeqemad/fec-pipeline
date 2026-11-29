"""Company names: the reviewed rules file, then one donor's own spellings of one employer."""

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
    if not variant or not canonical or not source or action not in ("rename", "spelling"):
        raise ValueError(f"Invalid employer rule on row {number}")
    return variant, canonical, anchor, action


def read_company_name_rules(with_spellings: bool = True) -> tuple[dict[str, str], list[tuple[str, str, str]]]:
    """Read variant -> canonical rules; a "spelling" row joins spellings but, unlike "rename", proves no company.

    A row with anchor_sub_id holds only for the donor of that filing, in all of that donor's filings.
    """
    aliases, scoped = {}, []
    for number, row in enumerate(read_rows(EMPLOYER_NAME_RULES_CSV), start=2):
        variant, canonical, anchor, action = _read_company_rule(number, row)
        if action == "spelling" and not with_spellings:
            continue
        if anchor:
            scoped.append((anchor, employer_rule_key(variant), canonical))
            continue
        if variant in aliases and aliases[variant] != canonical:
            raise ValueError(f"Conflicting employer rule on row {number}")
        aliases[variant] = canonical
    return aliases, scoped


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


def documented_employer_name(name: object) -> str | None:
    """Return the reviewed name for a company spelling, or None if the rules do not list it."""
    return _ALIASES.get(employer_rule_key(name))


def _scoped_employer_rules(df: pd.DataFrame) -> dict:
    # Resolve evidence to its current donor; never match by company.
    confirmed = df["entity_type"].eq("INDIVIDUAL") & df["identity_status"].eq("confirmed")
    anchors = dict(zip(df.loc[confirmed, "sub_id"].astype(str), df.loc[confirmed, "donor_key"], strict=True))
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
    return rules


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
    """Apply the reviewed names to the current employer, then join one donor's spellings; never fill a missing one."""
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
    return int(different.sum()) + _name_short_employers(df, scoped) + _join_own_spellings(df)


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


def own_spelling_pairs(df: pd.DataFrame) -> list[tuple[str, str, int, str, int, str]]:
    """Find two employer names of one confirmed donor that may be one company.

    Each pair is (donor, name, its filings, other name, its filings, what parts them): "legal form" when only THE
    or a legal form does, "slip" when a typing slip does. The name filed more comes first.
    """
    counts = _employers_of_confirmed_donors(df).value_counts()
    several = counts.groupby(level="donor_key").transform("size") > 1
    pairs = []
    for donor, names in counts[several].groupby(level="donor_key"):
        filed = names.droplevel("donor_key")
        keys = {name: company_spelling_key(name) for name in filed.index}
        for more, less in combinations(filed.index, 2):
            apart = "legal form" if keys[more] == keys[less] else "slip" if _is_slip(keys[more], keys[less]) else ""
            if apart:
                pairs.append((donor, more, int(filed[more]), less, int(filed[less]), apart))
    return pairs


def _spelling_to_keep(pair: tuple, filers: pd.Series) -> str | None:
    """Return the name one donor's pair of spellings keeps, or None when the filings do not decide."""
    _donor, more, count_more, less, count_less, apart = pair
    # In order: the name that is reviewed, the name this donor files more, the name more donors file.
    one, two = (
        (bool(documented_employer_name(name)), count, int(filers[name]))
        for name, count in ((more, count_more), (less, count_less))
    )
    # Two reviewed names are two decisions already taken.
    if one == two or (one[0] and two[0]):
        return None
    keep, dropped = (more, less) if one > two else (less, more)
    # A slip that other donors file is a name of its own: MILLENNIUM is no slip of MILLENIUM.
    if apart == "slip" and filers[dropped] > 1:
        return None
    return keep


def _join_own_spellings(df: pd.DataFrame) -> int:
    """One confirmed donor's employer filed less takes the spelling that donor files more (ACUTIY, ACUITY CAPITAL).

    The two are THE, a legal form or a typing slip apart; the same donor filing both is the proof, so nobody
    else's filing changes. What the filings do not decide stays apart and is listed in employer_spellings.csv.
    """
    filed = _employers_of_confirmed_donors(df)
    filers = filed.drop_duplicates()["contributor_employer"].value_counts()
    kept: dict[tuple[str, str], str] = {}
    for pair in own_spelling_pairs(df):
        keep = _spelling_to_keep(pair, filers)
        if keep:
            dropped = pair[3] if keep == pair[1] else pair[1]
            kept.setdefault((pair[0], dropped), keep)

    def last_name(donor: str, name: str) -> str:
        # ACUTIY -> ACUITY CAPITAL -> ACUITY CAPITAL LLC: follow to the name that is kept.
        while (donor, name) in kept:
            name = kept[(donor, name)]
        return name

    filings = zip(filed["donor_key"], filed["contributor_employer"], strict=True)
    names = pd.Series([last_name(donor, name) for donor, name in filings], index=filed.index, dtype=object)
    different = names.ne(filed["contributor_employer"])
    df.loc[filed.index[different], "contributor_employer"] = names[different]
    return int(different.sum())
