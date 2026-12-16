"""Read each contributor's name and entity type once."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from fec import common
from fec.clean import work

# The category of a contributor that is not a person.
CATEGORY_OF_TYPE = {"ORGANIZATION": "ORGANIZATION", "COMMITTEE/PAC": "POLITICAL COMMITTEE"}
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
    rules = NameRules()
    for row in common.select_action_rows(rows, "name_fix") + common.select_action_rows(rows, "entity_type"):
        if bool(row["sub_id"]) == bool(row["name_a"]):
            raise ValueError(f"{row['where']} names neither one filing (sub_id) nor one name (name_a)")
        found, key = (rules.by_sub_id, row["sub_id"]) if row["sub_id"] else (rules.by_name, row["name_a"])
        if key in found:
            raise ValueError(f"{row['where']} names {key} again: one name has one row")
        found[key] = NameRule(row["canonical_name"] or row["name_a"], row["entity_type"])
    return rules


def read_names(df: pd.DataFrame, name_rules: NameRules, company_names: work.CompanyNames) -> None:
    """Write each filing's name, name boxes and entity type."""
    _tidy_filed_names(df)
    filed_type = df["fec_entity_type"].map(_FEC_ENTITY_TYPES)
    people = df.index[filed_type.eq("INDIVIDUAL")]
    boxes = [common.uppercase_series(df.loc[people, column]) for column in _NAME_COLUMNS]
    filed = list(zip(*boxes, strict=True))
    read = {key: read_name(*key) for key in set(filed)}
    for position, column in enumerate(_NAME_COLUMNS):
        df.loc[people, column] = pd.Series([read[key][position] or np.nan for key in filed], index=people, dtype=object)
    committees = filed_type.eq("COMMITTEE/PAC")
    df.loc[committees, "contributor_name"] = df.loc[committees, "contributor_name"].map(_shorten_committee_name)

    by_name = df["contributor_name"].map(name_rules.by_name)
    reviewed = df["sub_id"].map(name_rules.by_sub_id).combine_first(by_name).dropna()
    corrected = reviewed.map(lambda rule: rule.name).astype(object)
    new_names = corrected[corrected.ne(df.loc[reviewed.index, "contributor_name"])]
    df.loc[new_names.index, "contributor_name"] = new_names
    people = new_names[filed_type[new_names.index].eq("INDIVIDUAL") & new_names.str.contains(",", regex=False)]
    parts = people.str.split(",", n=1)
    df.loc[people.index, "contributor_last_name"] = parts.str[0].str.strip()
    df.loc[people.index, "contributor_first_name"] = parts.str[1].str.strip()
    reviewed_type = reviewed.map(lambda rule: rule.entity_type)
    reviewed_type = reviewed_type[reviewed_type.ne("")]
    df.loc[reviewed_type.index, ["contributor_employer", "contributor_occupation"]] = np.nan

    df["entity_type"] = reviewed_type.reindex(df.index).fillna(filed_type)
    df["occupation_category"] = df["entity_type"].map(CATEGORY_OF_TYPE)
    _apply_business_names(df, company_names)


def _tidy_filed_names(df: pd.DataFrame) -> None:
    """Tidy the filed names before they are read."""
    df["contributor_name"] = (
        df["contributor_name"]
        .astype(str)
        .str.replace("[`;]", "", regex=True)
        .str.replace(r"^\.+", "", regex=True)
        .str.replace(r",\s*\.+\s*", ", ", regex=True)
        .str.replace(r",{2,}", ",", regex=True)
        .str.replace(r"\s*-\s*$", "", regex=True)
        .str.replace(r"\b([A-Z])\.([A-Z]{2,})", r"\1 \2", regex=True)
        .str.strip()
        .str.replace(r"\s+", " ", regex=True)
    )


def read_name(name: str, first: str, last: str) -> tuple[str, str, str]:
    """Return a person's name and two name boxes."""
    name, first, last = _tidy(name), _tidy(first).lstrip(". "), _tidy(last)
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
    return " ".join(text.replace("''", "'").replace(".", " ").split()).replace(" ,", ",")


def _shorten_committee_name(name: str) -> str:
    """Write a committee name without its ending words."""
    name = _COMMITTEE_TAIL_RE.sub("", name).strip().rstrip(",").strip()
    name = _TITLE_PERIOD_RE.sub(r"\1 ", name.replace("''", "'"))
    return re.sub(r"\s+", " ", name).strip()


def _apply_business_names(df: pd.DataFrame, company_names: work.CompanyNames) -> None:
    """Give organizations and committees their reviewed names."""
    names = df.loc[df["entity_type"].ne("INDIVIDUAL"), "contributor_name"]
    kinds = df.loc[names.index, "entity_type"]
    keys = names.map(work.make_employer_rule_key)
    organization = keys.isin(set(keys[kinds.eq("ORGANIZATION")]))
    cleaned = names.where(~organization, names.map(lambda name: work.get_reviewed_employer_name(name, company_names)))
    committee = kinds.eq("COMMITTEE/PAC") & ~organization & ~names.str.contains(_FOR_STATE_RE)
    cleaned = cleaned.where(~committee, names.str.replace(common.LEGAL_SUFFIX_RE, "", regex=True).str.strip())
    cleaned = names.map(lambda name: work.get_documented_employer_name(name, company_names)).fillna(cleaned)
    changed = cleaned.ne(names) & cleaned.ne("")
    df.loc[changed[changed].index, "contributor_name"] = cleaned[changed]
