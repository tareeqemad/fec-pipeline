"""Read each contributor's name and entity type once."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from fec import common
from fec.clean import work

# FEC entity codes; a candidate (CAN) giving is a person.
_FEC_ENTITY_TYPES = common.get_word_map("fec_entity_types")
# Keep campaign phrases such as ROB FOR PA intact.
_FOR_STATE_RE = re.compile(r"\bFOR (?:" + "|".join(sorted(common.US_STATES)) + r")$")
_COMMITTEE_TAIL_RE = re.compile(r",\s+[A-Z][A-Z.\s]{0,30}$")
_TITLES = common.get_words("name_titles")
_ENDINGS = common.get_words("name_endings")
_ENDINGS_AFTER_A_COMMA = common.get_words("endings_after_a_comma")
_TITLE_PERIOD_RE = re.compile(r"\b([A-Z]|" + "|".join(sorted(common.get_words("committee_title_periods"))) + r")\.")
_ONLY_A_TITLE = common.get_words("pure_title")
_NAME_COLUMNS = ("contributor_name", "contributor_first_name", "contributor_last_name")


@dataclass(frozen=True)
class NameRule:
    """A reviewed name of a filing and its type."""

    name: str
    entity_type: str


@dataclass(frozen=True)
class NameRules:
    """The name_fix and entity_type rows, by filing and by name."""

    by_sub_id: dict[str, NameRule] = field(default_factory=dict)
    by_name: dict[str, NameRule] = field(default_factory=dict)


def build_name_rules(rows: list[dict]) -> NameRules:
    """Read the name_fix and entity_type rows."""
    name_rules = NameRules()
    for row in common.select_action_rows(rows, "name_fix") + common.select_action_rows(rows, "entity_type"):
        if bool(row["sub_id"]) == bool(row["name_a"]):
            raise ValueError(f"{row['where']} names neither one filing (sub_id) nor one name (name_a)")
        found, key = (name_rules.by_sub_id, row["sub_id"]) if row["sub_id"] else (name_rules.by_name, row["name_a"])
        if key in found:
            raise ValueError(f"{row['where']} names {key} again: one name has one row")
        found[key] = NameRule(row["canonical_name"] or row["name_a"], row["entity_type"])
    return name_rules


def read_names(df: pd.DataFrame, name_rules: NameRules, company_names: work.CompanyNames) -> None:
    """Write each filing's name, name boxes and entity type."""
    filed_type = df["fec_entity_type"].map(_FEC_ENTITY_TYPES)
    boxes = zip(*(common.uppercase_series(df[column]) for column in _NAME_COLUMNS), filed_type, strict=True)
    read = pd.DataFrame([_read_filed_name(*filed) for filed in boxes], index=df.index, columns=list(_NAME_COLUMNS))
    by_name = read["contributor_name"].map(name_rules.by_name)
    reviewed = df["sub_id"].map(name_rules.by_sub_id).combine_first(by_name).dropna()
    reviewed_name = reviewed.map(lambda rule: rule.name).astype(object)
    reviewed_type = reviewed.map(lambda rule: rule.entity_type)
    df["entity_type"] = reviewed_type[reviewed_type.ne("")].reindex(df.index).fillna(filed_type)
    person = df["entity_type"].eq("INDIVIDUAL")
    name = reviewed_name.reindex(df.index).fillna(read["contributor_name"])
    name[~person] = _name_businesses(name[~person], df.loc[~person, "entity_type"], company_names)
    with_comma = person[reviewed_name.index] & reviewed_name.str.contains(",", regex=False)
    split = reviewed_name[with_comma].str.split(",", n=1)
    read.loc[split.index, "contributor_last_name"] = split.str[0].str.strip()
    read.loc[split.index, "contributor_first_name"] = split.str[1].str.strip()
    df["contributor_name"] = name
    df["contributor_last_name"] = read["contributor_last_name"].where(person, name).replace("", np.nan)
    df["contributor_first_name"] = read["contributor_first_name"].where(person, "").replace("", np.nan)


def _read_filed_name(name: str, first: str, last: str, filed_type: object) -> tuple[str, str, str]:
    """Read a filed name and boxes by the FEC type."""
    if filed_type == "INDIVIDUAL":
        return read_name(name, first, last)
    name = _tidy_name(name)
    return (_shorten_committee_name(name) if filed_type == "COMMITTEE/PAC" else name), first, last


def _tidy_name(name: str) -> str:
    """Tidy a filed name's stray punctuation and spaces."""
    name = re.sub(r"^\.+", "", _tidy(name))
    name = re.sub(r",\s*\.+\s*", ", ", name)
    name = re.sub(r",{2,}", ",", name)
    name = re.sub(r"\s*-\s*$", "", name)
    name = re.sub(r"\b([A-Z])\.([A-Z]{2,})", r"\1 \2", name)
    return " ".join(name.split())


def read_name(name: str, first: str, last: str) -> tuple[str, str, str]:
    """Return a person's name and two name boxes."""
    name, first, last = _tidy_name(name), _tidy(first).lstrip(". "), _tidy(last)
    first = re.sub(r"\b([A-Z])\.(?=[A-Z]{2})", r"\1. ", first)
    parts = [part.strip() for part in name.split(",")]
    last, first = _read_surname_and_given_name(parts, last, first)
    given = _drop_titles(first.split())
    first = " ".join(given)
    last = _drop_endings(last)
    if first == last and " " in first:
        first, _, last = first.partition(" ")
    if first and parts[0] == last:
        first = _add_filed_given_names(name, first, given)
    if first in _ONLY_A_TITLE:
        first = ""
    if not first and len(last.split()) == 2:
        first, last = last.split()
    if first and last:
        name = f"{last}, {first}"
    return _drop_periods(name), _drop_periods(first), _drop_periods(last)


def _tidy(text: str) -> str:
    """Drop backticks and semicolons, and collapse spaces."""
    return re.sub(r"\s+", " ", re.sub(r"[`;]", "", text)).strip().replace("''", "'")


def _read_surname_and_given_name(parts: list[str], last: str, first: str) -> tuple[str, str]:
    """Split a filed name into surname and given name."""
    if len(parts) == 3 and parts[1].replace(".", "").replace(" ", "") in _ENDINGS:
        return parts[0], parts[2].rstrip(".")
    if not last and len(parts) == 2:
        return parts[0], first
    return last, first


def _drop_titles(given: list[str]) -> list[str]:
    """Drop a title before the given name."""
    while len(given) > 1 and given[0].replace(".", "") in _TITLES:
        given.pop(0)
    return given


def _drop_endings(last: str) -> str:
    """Drop a generation or credential ending from the surname."""
    family = last.replace(",", " ").split()
    while len(family) > 1 and (
        family[-1].replace(".", "") in _ENDINGS or ("," in last and family[-1] in _ENDINGS_AFTER_A_COMMA)
    ):
        family.pop()
    return " ".join(family)


def _add_filed_given_names(name: str, first: str, given: list[str]) -> str:
    """Add given names filed in the first-name box."""
    filed_first = name.partition(",")[2].strip().split()
    extra = filed_first[len(given) :]
    if filed_first[: len(given)] != given or not extra:
        return first
    if all(re.fullmatch(r"[A-Z][A-Z'-]+", word) and word not in _ONLY_A_TITLE and word not in given for word in extra):
        return " ".join(filed_first)
    return first


def _drop_periods(text: str) -> str:
    """Drop the periods of a name and their spaces."""
    return " ".join(text.replace(".", " ").split()).replace(" ,", ",")


def _shorten_committee_name(name: str) -> str:
    """Write a committee name without its ending words."""
    name = _COMMITTEE_TAIL_RE.sub("", name).strip().rstrip(",").strip()
    return " ".join(_TITLE_PERIOD_RE.sub(r"\1 ", name).split())


def _name_businesses(names: pd.Series, kinds: pd.Series, company_names: work.CompanyNames) -> pd.Series:
    """Return organizations' and committees' reviewed names."""
    keys = names.map(work.make_employer_rule_key)
    organizations = set(keys[kinds.eq("ORGANIZATION")])
    named = [
        _name_business(name, kind, key in organizations, company_names)
        for name, kind, key in zip(names, kinds, keys, strict=True)
    ]
    return pd.Series(named, index=names.index, dtype=object)


def _name_business(name: str, kind: str, organization: bool, company_names: work.CompanyNames) -> str:
    """Return one organization's or committee's reviewed name."""
    reviewed = work.get_documented_employer_name(name, company_names)
    if reviewed is not None:
        named = reviewed
    elif organization:
        named = work.get_reviewed_employer_name(name, company_names)
    elif kind == "COMMITTEE/PAC" and not _FOR_STATE_RE.search(name):
        named = common.LEGAL_SUFFIX_RE.sub("", name).strip()
    else:
        named = name
    return named or name
