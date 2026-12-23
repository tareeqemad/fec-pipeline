"""Read each contributor's name and entity type once."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cache

import numpy as np
import pandas as pd

from fec.cleaning import companies
from fec.shared import rules, text_tools, word_lists

# FEC entity codes; a candidate (CAN) giving is a person.
_FEC_ENTITY_TYPES = word_lists.get_word_map("fec_entity_types")
# Keep campaign phrases such as ROB FOR PA intact.
_FOR_STATE_RE = re.compile(r"\bFOR (?:" + "|".join(sorted(word_lists.US_STATES)) + r")$")
_COMMITTEE_TAIL_RE = re.compile(r",\s+[A-Z][A-Z.\s]{0,30}$")
_TITLES = word_lists.get_words("name_titles")
_ENDINGS = word_lists.get_words("name_endings")
_ENDINGS_AFTER_A_COMMA = word_lists.get_words("endings_after_a_comma")
_TITLE_PERIOD_RE = re.compile(r"\b([A-Z]|" + "|".join(sorted(word_lists.get_words("committee_title_periods"))) + r")\.")
_ONLY_A_TITLE = word_lists.get_words("pure_title")
_NAME_COLUMNS = ("contributor_name", "contributor_first_name", "contributor_last_name")


# A reviewed name of a filing and its type.
@dataclass(frozen=True)
class NameRule:
    name: str
    entity_type: str


# The name_fix rows, by filing and by name.
@dataclass(frozen=True)
class NameRules:
    by_sub_id: dict[str, NameRule] = field(default_factory=dict)
    by_name: dict[str, NameRule] = field(default_factory=dict)


# Read the name_fix rows.
def build_name_rules(rows: list[dict]) -> NameRules:
    name_rules = NameRules()
    for row in rules.select_action_rows(rows, "name_fix"):
        if bool(row["sub_id"]) == bool(row["name_a"]):
            raise ValueError(f"{row['where']} names neither one filing (sub_id) nor one name (name_a)")
        found, key = (name_rules.by_sub_id, row["sub_id"]) if row["sub_id"] else (name_rules.by_name, row["name_a"])
        found[key] = NameRule(row["canonical_name"], row["entity_type"])
    return name_rules


# Write each filing's name, name boxes and entity type.
def read_names(df: pd.DataFrame, name_rules: NameRules, company_names: companies.CompanyNames) -> None:
    filed_types = df["fec_entity_type"].map(_FEC_ENTITY_TYPES)
    boxes = (text_tools.uppercase_series(df[column]) for column in _NAME_COLUMNS)
    read = []
    for sub_id, filed_type, *filed in zip(df["sub_id"], filed_types, *boxes, strict=True):
        name, first, last = _read_name_boxes(*filed, filed_type)
        entity_type = filed_type
        rule = name_rules.by_sub_id.get(sub_id) or name_rules.by_name.get(name)
        if rule:
            name, entity_type = rule.name, rule.entity_type or filed_type
        if entity_type != "INDIVIDUAL":
            name = _name_business(name, entity_type, company_names)
            first, last = "", name
        elif rule and "," in name:
            last, first = (part.strip() for part in name.split(",", 1))
        read.append((name, first or np.nan, last or np.nan, entity_type))
    columns = [*_NAME_COLUMNS, "entity_type"]
    df[columns] = pd.DataFrame(read, index=df.index, columns=columns, dtype="str")


# Read a filed name and boxes by the FEC type.
@cache
def _read_name_boxes(name: str, first: str, last: str, filed_type: object) -> tuple[str, str, str]:
    if filed_type == "INDIVIDUAL":
        return read_name(name, first, last)
    name = _tidy_name(name)
    return (_shorten_committee_name(name) if filed_type == "COMMITTEE/PAC" else name), first, last


# Tidy a filed name's stray punctuation and spaces.
def _tidy_name(name: str) -> str:
    name = re.sub(r"^\.+", "", _tidy(name))
    name = re.sub(r",\s*\.+\s*", ", ", name)
    name = re.sub(r",{2,}", ",", name)
    name = re.sub(r"\s*-\s*$", "", name)
    name = re.sub(r"\b([A-Z])\.([A-Z]{2,})", r"\1 \2", name)
    return " ".join(name.split())


# Return a person's name and two name boxes.
def read_name(name: str, first: str, last: str) -> tuple[str, str, str]:
    name, first, last = _tidy_name(name), _tidy(first).lstrip(". "), _tidy(last)
    first = re.sub(r"\b([A-Z])\.(?=[A-Z]{2})", r"\1. ", first)
    parts = [part.strip() for part in name.split(",")]
    last, first = _split_name(parts, last, first)
    given = first.split()
    while len(given) > 1 and given[0].replace(".", "") in _TITLES:
        given.pop(0)
    first = " ".join(given)
    last = _drop_endings(last)
    if first == last and " " in first:
        first, _, last = first.partition(" ")
    if first and parts[0] == last:
        first = _add_given_names(name, first, given)
    if first in _ONLY_A_TITLE:
        first = ""
    if not first and len(last.split()) == 2:
        first, last = last.split()
    if first and last:
        name = f"{last}, {first}"
    return _drop_periods(name), _drop_periods(first), _drop_periods(last)


# Drop backticks and semicolons, and collapse spaces.
def _tidy(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[`;]", "", text)).strip().replace("''", "'")


# Split a filed name into surname and given name.
def _split_name(parts: list[str], last: str, first: str) -> tuple[str, str]:
    if len(parts) == 3 and parts[1].replace(".", "").replace(" ", "") in _ENDINGS:
        return parts[0], parts[2].rstrip(".")
    return last, first


# Drop a generation or credential ending from the surname.
def _drop_endings(last: str) -> str:
    family = last.replace(",", " ").split()
    while len(family) > 1 and (
        family[-1].replace(".", "") in _ENDINGS or ("," in last and family[-1] in _ENDINGS_AFTER_A_COMMA)
    ):
        family.pop()
    return " ".join(family)


# Add given names filed in the first-name box.
def _add_given_names(name: str, first: str, given: list[str]) -> str:
    filed_first = name.partition(",")[2].strip().split()
    extra = filed_first[len(given) :]
    if filed_first[: len(given)] != given or not extra:
        return first
    if all(re.fullmatch(r"[A-Z][A-Z'-]+", word) and word not in _ONLY_A_TITLE and word not in given for word in extra):
        return " ".join(filed_first)
    return first


# Drop the periods of a name and their spaces.
def _drop_periods(text: str) -> str:
    return " ".join(text.replace(".", " ").split()).replace(" ,", ",")


# Write a committee name without its ending words.
def _shorten_committee_name(name: str) -> str:
    name = _COMMITTEE_TAIL_RE.sub("", name).strip().rstrip(",").strip()
    return " ".join(_TITLE_PERIOD_RE.sub(r"\1 ", name).split())


# Return the shown name of an organization or committee.
def _name_business(name: str, kind: str, company_names: companies.CompanyNames) -> str:
    if kind == "ORGANIZATION":
        return companies.get_employer_spelling(name, company_names)
    return name if _FOR_STATE_RE.search(name) else word_lists.LEGAL_SUFFIX_RE.sub("", name).strip()
