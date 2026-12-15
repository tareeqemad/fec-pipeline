"""Company names: the reviewed rules file decides; code tidies punctuation and lists what a person should read."""

import re
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path

import pandas as pd
from rapidfuzz.distance import OSA

from fec.common.files import read_rows
from fec.common.log import get_logger
from fec.common.settings import EMPLOYER_NAME_RULES_CSV
from fec.common.text import filled_text
from fec.vocabulary.legal_forms import LEGAL_FORMS
from fec.vocabulary.tables import CONFIG_DIR, ordered_words, words

logger = get_logger(__name__)

# What a row of employer_name_rules.csv does: see read_company_names.
EMPLOYER_RULE_ACTIONS = ("rename", "spelling", "apart")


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
    if not variant or not canonical or not source or action not in EMPLOYER_RULE_ACTIONS:
        raise ValueError(f"Invalid employer rule on row {number}")
    return variant, canonical, anchor, action


def _read_name_rules(rows: list[dict], with_spellings: bool) -> tuple[dict[str, str], list[tuple[str, str, str]]]:
    """Read variant -> canonical rules; a "spelling" row joins spellings but, unlike "rename", proves no company.

    A row with anchor_sub_id holds only for the donor of that filing, in all of that donor's filings. An "apart"
    row joins nothing and is read by _read_names_kept_apart.
    """
    aliases, scoped = {}, []
    for number, row in enumerate(rows, start=2):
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


def _read_names_kept_apart(rows: list[dict]) -> tuple[set[frozenset[str]], list[tuple[str, frozenset[str]]]]:
    """Read the "apart" rows: two names a person read and found not to be one company.

    A row with no anchor_sub_id holds for every donor; a row with one holds for the donor of that filing only
    (WELLS FARGO and WELLS FARGO ADVISORS: a unit for one donor, while another donor's row joins them).
    """
    for_everyone, for_one_donor = set(), []
    for number, row in enumerate(rows, start=2):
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


def _check_names_kept_apart(aliases: dict[str, str], kept_apart: set[frozenset[str]]) -> None:
    # One row says the two are one company and another says they are not: a person must settle it.
    for pair in kept_apart:
        if len({aliases.get(name, name) for name in pair}) == 1:
            raise ValueError(f"Employer rules both join and keep apart: {sorted(pair)}")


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


@dataclass(frozen=True)
class CompanyNames:
    """The reviewed company names of employer_name_rules.csv, as read_company_names reads them."""

    # A spelling (employer_rule_key) -> its reviewed name, for every donor.
    aliases: dict[str, str] = field(default_factory=dict)
    # (anchor sub_id, spelling, reviewed name): a row that holds for the donor of that filing only.
    scoped: tuple[tuple[str, str, str], ...] = ()
    # Two names a person read and found not to be one company: for every donor, and for the donor of one filing.
    apart_for_everyone: frozenset[frozenset[str]] = frozenset()
    apart_for_one_donor: tuple[tuple[str, frozenset[str]], ...] = ()
    # The names a "rename" row writes or reads, for every donor or for one: each names a company.
    renamed: frozenset[str] = frozenset()


def read_company_names(path: Path = EMPLOYER_NAME_RULES_CSV) -> CompanyNames:
    """Read employer_name_rules.csv; stop on a row without a name, a source or a known action, or on a conflict."""
    rows = read_rows(path)
    synonyms, scoped = _read_name_rules(rows, with_spellings=True)
    # Resolve explicit chains; a spelling cannot acquire two meanings globally.
    _resolve_chains(synonyms)
    aliases = _build_aliases(synonyms)
    apart_for_everyone, apart_for_one_donor = _read_names_kept_apart(rows)
    _check_names_kept_apart(aliases, apart_for_everyone)
    renames, scoped_renames = _read_name_rules(rows, with_spellings=False)
    renamed = set(renames) | set(renames.values())
    renamed |= {name for _anchor, variant, canonical in scoped_renames for name in (variant, canonical)}
    return CompanyNames(
        aliases=aliases,
        scoped=tuple(scoped),
        apart_for_everyone=frozenset(apart_for_everyone),
        apart_for_one_donor=tuple(apart_for_one_donor),
        renamed=frozenset(renamed),
    )


def documented_employer_name(name: object, company_names: CompanyNames) -> str | None:
    """Return the reviewed name for a company spelling, or None if the rules do not list it."""
    return company_names.aliases.get(employer_rule_key(name))


def _anchor_donors(df: pd.DataFrame) -> dict[str, str]:
    # Resolve evidence to its current donor; never match by company.
    confirmed = df["entity_type"].eq("INDIVIDUAL") & df["identity_status"].eq("confirmed")
    return dict(zip(df.loc[confirmed, "sub_id"].astype(str), df.loc[confirmed, "donor_key"].astype(str), strict=True))


def names_kept_apart_for_donors(df: pd.DataFrame, company_names: CompanyNames) -> set[tuple[str, frozenset[str]]]:
    """Return (donor, pair) for each "apart" row that holds for one donor only."""
    anchors = _anchor_donors(df)
    return {(anchors[anchor], pair) for anchor, pair in company_names.apart_for_one_donor if anchor in anchors}


def _check_donor_rules(rules: dict[tuple[str, str], str], apart_for_donors: set, company_names: CompanyNames) -> None:
    # A row for one donor may not join what is kept apart, nor lead to another row of that donor.
    for (donor, variant), name in rules.items():
        pair = frozenset((variant, employer_rule_key(name)))
        if pair in company_names.apart_for_everyone or (donor, pair) in apart_for_donors:
            raise ValueError(f"The employer rule of donor {donor} joins names kept apart: {variant}")
        if rules.get((donor, employer_rule_key(name)), name) != name:
            raise ValueError(f"The employer rule of donor {donor} leads to another row: write it to the last name")


def _scoped_employer_rules(df: pd.DataFrame, company_names: CompanyNames) -> dict:
    anchors = _anchor_donors(df)
    rules, missing = {}, []
    for anchor, variant, canonical in company_names.scoped:
        donor = anchors.get(anchor)
        if not donor:
            missing.append(anchor)
            continue
        name = reviewed_employer_name(canonical, company_names)
        key = (str(donor), variant)
        if key in rules and rules[key] != name:
            raise ValueError(f"Conflicting employer rules for evidence filing {anchor}")
        rules[key] = name
    _check_donor_rules(rules, names_kept_apart_for_donors(df, company_names), company_names)
    if missing:
        logger.warning("WARNING: %s employer rules found no confirmed filing: %s", len(missing), ", ".join(missing[:5]))
    return rules


def _find_scoped_name(key: str, donor_key: str, scoped: dict[tuple[str, str], str], aliases: dict) -> str | None:
    for spelling in (key, employer_rule_key(aliases.get(key, key))):
        target = scoped.get((str(donor_key), spelling))
        if target:
            return target
    return None


def reviewed_employer_name(
    name: object, company_names: CompanyNames, donor_key: str = "", scoped: dict | None = None
) -> str:
    """Return the reviewed spelling of an employer name; a rule for this donor wins."""
    if not isinstance(name, str):
        return ""
    key = employer_rule_key(name)
    if scoped:
        target = _find_scoped_name(key, donor_key, scoped, company_names.aliases)
        if target:
            return target
    if key in company_names.aliases:
        return company_names.aliases[key]
    return _tidy_employer_name(name)


def canonicalize_current_employers(df: pd.DataFrame, company_names: CompanyNames) -> int:
    """Apply the reviewed names to the current employer; never fill a missing one, never choose between two names."""
    scoped = _scoped_employer_rules(df, company_names)
    values = df.loc[df["entity_type"].eq("INDIVIDUAL") & df["contributor_employer"].notna(), "contributor_employer"]
    rows = values.index
    donors = filled_text(df.loc[rows, "donor_key"])
    confirmed = df.loc[rows, "identity_status"].eq("confirmed")
    filings = zip(values, donors, confirmed, strict=True)
    names = [
        reviewed_employer_name(text, company_names, donor, scoped if known else None) for text, donor, known in filings
    ]
    names = pd.Series(names, index=rows, dtype=object)
    different = names.ne(values)
    df.loc[rows[different], "contributor_employer"] = names[different]
    return int(different.sum()) + _name_short_employers(df, scoped)


def _name_short_employers(df: pd.DataFrame, scoped: dict) -> int:
    """Give a short employer kept aside (NM) the name a reviewed rule of this donor gives it; the others stay empty."""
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


# What starts a second organisation written after the first one in one box.
_SEPARATORS = words("company_name_separators")
# A company word written short and a word it can stand for (ENT is ENTERTAINMENT or ENTERPRISES): read only to
# find a pair for the report, word by word; no name is written out.
_SHORT_WORDS = {(row["short"], row["word"]) for row in read_rows(CONFIG_DIR / "company_short_words.csv")}


def _differ_by_short_words(key: str, other: str) -> bool:
    """Tell whether two names have the same words but for words written short in one (ROBICO MGMT, MANAGEMENT)."""
    words_a, words_b = key.split(), other.split()
    if len(words_a) != len(words_b):
        return False
    differing = [(a, b) for a, b in zip(words_a, words_b, strict=True) if a != b]
    return bool(differing) and all((a, b) in _SHORT_WORDS or (b, a) in _SHORT_WORDS for a, b in differing)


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


def _initials(name: str) -> str:
    return "".join(word[0] for word in name.split() if word[0].isalpha())


def _what_parts(key: str, other: str) -> str:
    """Return what parts two company names of one donor.

    "legal form", "slip", "shorter name" (one name starts with every word of the other), "second name after a
    separator" (ACME / BETA beside ACME: two organisations named together), "initials" (BMA beside BRAMAN
    MANAGEMENT ASSOCIATION), "short word" (ROBICO MGMT beside ROBICO MANAGEMENT), or nothing. An apostrophe is
    no difference here (EDDIES, EDDIE'S OF ROLAND PARK).
    """
    key, other = key.replace("'", ""), other.replace("'", "")
    if key == other:
        return "legal form"
    if _is_slip(key, other):
        return "slip"
    if _differ_by_short_words(key, other):
        return "short word"
    shorter, longer = sorted((key, other), key=len)
    if longer.startswith(shorter + " "):
        rest = longer[len(shorter) :].split()
        return "second name after a separator" if rest[0] in _SEPARATORS else "shorter name"
    if " " not in shorter and len(shorter) >= 2 and len(longer.split()) >= 2 and _initials(longer) == shorter:
        return "initials"
    return ""


def own_spelling_pairs(df: pd.DataFrame, company_names: CompanyNames) -> list[tuple[str, str, str, str]]:
    """Find two employer names of one confirmed donor that may be one company and that no reviewed row settles.

    Each pair is (donor, name, other name, what parts them): "legal form" when only THE or a legal form does,
    "slip" when a typing slip does, "shorter name" when one name starts with all the words of the other. Code
    joins none of them: the same text can be one firm written short, a unit of it, a firm renamed, or another
    firm (docs/decisions.md, 2026-12-14). A reviewed row decides.
    """
    filed = _employers_of_confirmed_donors(df).drop_duplicates()
    apart_for_donors = names_kept_apart_for_donors(df, company_names)
    pairs = []
    for donor, names in filed.groupby("donor_key")["contributor_employer"]:
        for name, other in combinations(sorted(names), 2):
            pair = frozenset((employer_rule_key(name), employer_rule_key(other)))
            if pair in company_names.apart_for_everyone or (str(donor), pair) in apart_for_donors:
                continue
            apart = _what_parts(company_spelling_key(name), company_spelling_key(other))
            if apart:
                pairs.append((str(donor), name, other, apart))
    return pairs
