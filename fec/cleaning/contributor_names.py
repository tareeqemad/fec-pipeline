"""One reading of a contributor's name, and the reviewed corrections to it."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from fec.cleaning.entity_types import set_entity_types
from fec.common.files import read_rows
from fec.common.settings import CONTRIBUTOR_NAME_RULES_CSV
from fec.common.text import upper_text
from fec.vocabulary.tables import words

RULE_TYPES = ("exact_name", "sub_id")
# The type a reviewed row may give a name: a name filed as a person's (BANK, FIRST CENTRAL) or a fund the committee
# words make a committee (MANZANITA ACTION FUND) can be an organisation. Empty: the type is read from the filing.
REVIEWED_ENTITY_TYPES = ("ORGANIZATION", "COMMITTEE/PAC")
# The words after a comma that ends a committee name: TEAM HAGERTY, BILL SEN.
_COMM_TAIL_RE = re.compile(r",\s+[A-Z][A-Z.\s]{0,30}$")


@dataclass(frozen=True)
class NameRule:
    """One row of contributor_name_rules.csv: the name a filing is given, and its reviewed type ('' when none)."""

    name: str
    entity_type: str


def _add_name_rule(rules: dict[str, dict], number: int, row: dict[str, str]) -> None:
    columns = ("rule_type", "sub_id", "raw_value", "corrected_value", "entity_type", "source")
    rule_type, sub_id, raw, corrected, entity_type, source = ((row.get(column) or "").strip() for column in columns)
    if rule_type not in RULE_TYPES:
        raise ValueError(f"Invalid name rule type on row {number}: {rule_type}")
    # A sub_id rule names its filing in the sub_id column; the others name the text as filed.
    key = sub_id if rule_type == "sub_id" else raw
    if not key or not corrected or not source or entity_type not in ("", *REVIEWED_ENTITY_TYPES):
        raise ValueError(f"Invalid name rule on row {number}")
    if key in rules[rule_type]:
        raise ValueError(f"Duplicate {rule_type} rule on row {number}: {key}")
    rules[rule_type][key] = NameRule(corrected, entity_type)


def read_contributor_name_rules(path: Path = CONTRIBUTOR_NAME_RULES_CSV) -> dict[str, dict[str, NameRule]]:
    """Read contributor_name_rules.csv: per type, the filed name or the sub_id, and the rule it is given."""
    rules = {rule_type: {} for rule_type in RULE_TYPES}
    for number, row in enumerate(read_rows(path), start=2):
        _add_name_rule(rules, number, row)
    return rules


_TITLES = words("name_titles")
_ENDINGS = words("name_endings")
# IV and V end a surname only when its box has a comma: SMITH, IV.
_ENDINGS_AFTER_A_COMMA = words("endings_after_a_comma")
# An initial or a title before a period in a committee name: J. SMITH, DR. JONES.
_TITLE_PERIOD_RE = re.compile(r"\b([A-Z]|" + "|".join(sorted(words("committee_title_periods"))) + r")\.")
# A first-name box that holds only a title or a credential: MRS, MD.
_ONLY_A_TITLE = words("pure_title")


def preclean_name_punctuation(df: pd.DataFrame) -> None:
    """Remove backticks, semicolons and stray dots from the filed name, collapse double commas.

    The first-name box needs no step of its own: read_name drops the same characters from it.
    """
    df["contributor_name"] = (
        df["contributor_name"]
        .astype(str)
        .str.replace("[`;]", "", regex=True)
        .str.replace(r"^\.+", "", regex=True)
        # Remove dots after the comma, keeping dotted tails like "N.A.".
        .str.replace(r",\s*\.+\s*", ", ", regex=True)
        .str.replace(r",{2,}", ",", regex=True)
        # trailing dash ("LEVY, ALLAN -") would leak into first_name
        .str.replace(r"\s*-\s*$", "", regex=True)
        # Separate "W.DAVID" while keeping abbreviations like "N.A.".
        .str.replace(r"\b([A-Z])\.([A-Z]{2,})", r"\1 \2", regex=True)
        .str.strip()
        .str.replace(r"\s+", " ", regex=True)
    )


def _tidy(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[`;]", "", text)).strip().replace("''", "'")


def _strip_periods(word: str) -> str:
    return word.replace(".", "")


def read_name(name: str, first: str, last: str) -> tuple[str, str, str]:
    """(contributor_name, first, last) of a person, from the three filed boxes, the name written LAST, FIRST."""
    name, first, last = _tidy(name), _tidy(first).lstrip(". "), _tidy(last)
    first = re.sub(r"\b([A-Z])\.(?=[A-Z]{2})", r"\1. ", first)  # W.DAVID becomes W. DAVID
    parts = [part.strip() for part in name.split(",")]
    last, first = _read_surname_and_given_name(parts, last, first)
    given = _drop_titles(first.split())
    first = " ".join(given)
    last = _drop_endings(last)
    if first == last and " " in first:
        first, _, last = first.partition(" ")  # JOHN SMITH in both boxes
    # More given names in the filed name than in the first-name box: HARRIS, S. WOLF.
    if first and parts[0] == last:
        first = _add_filed_given_names(name, first, given)
    if first in _ONLY_A_TITLE:
        first = ""
    if not first and len(last.split()) == 2:
        first, last = last.split()
    if first and last:
        name = f"{last}, {first}"
    # One form for every person's name: no period, in the name and in its two boxes alike (PHILIP H. and
    # PHILIP H are one spelling). A period carries no information, and a later step must not put it back.
    return _without_periods(name), _without_periods(first), _without_periods(last)


def _read_surname_and_given_name(parts: list[str], last: str, first: str) -> tuple[str, str]:
    # LAST, MD, FIRST: a credential between the surname and the given name.
    if len(parts) == 3 and _strip_periods(parts[1]).replace(" ", "") in _ENDINGS:
        return parts[0], parts[2].rstrip(".")
    # An empty surname box: the surname is the part before the comma.
    if not last and len(parts) == 2:
        return parts[0], first
    return last, first


def _drop_titles(given: list[str]) -> list[str]:
    # A title before the given name: DR, MRS. One word always stays.
    while len(given) > 1 and _strip_periods(given[0]) in _TITLES:
        given.pop(0)
    return given


def _drop_endings(last: str) -> str:
    # A generation or a credential after the surname: JR, III, MD. One word always stays.
    # IV and V count only when the surname box has a comma: SMITH, IV.
    family = last.replace(",", " ").split()
    while len(family) > 1 and (
        _strip_periods(family[-1]) in _ENDINGS or ("," in last and family[-1] in _ENDINGS_AFTER_A_COMMA)
    ):
        family.pop()
    return " ".join(family)


def _add_filed_given_names(name: str, first: str, given: list[str]) -> str:
    filed_first = name.partition(",")[2].strip().split()
    extra = filed_first[len(given) :]
    if filed_first[: len(given)] != given or not extra:
        return first
    if all(re.fullmatch(r"[A-Z][A-Z'-]+", word) and word not in _ONLY_A_TITLE and word not in given for word in extra):
        return " ".join(filed_first)
    return first


def _without_periods(text: str) -> str:
    # The space a period leaves before the comma goes too, so that reading the result again changes nothing.
    return " ".join(text.replace("''", "'").replace(".", " ").split()).replace(" ,", ",")


def _remove_periods(name: str) -> str:
    name = _TITLE_PERIOD_RE.sub(r"\1 ", name.replace("''", "'"))
    return re.sub(r"\s+", " ", name).strip()


def clean_names(df: pd.DataFrame) -> None:
    """Read every person's name once; a committee's name loses its tail after a comma and its periods."""
    people = df.index[df["entity_type"].eq("INDIVIDUAL")]
    columns = ("contributor_name", "contributor_first_name", "contributor_last_name")
    boxes = [upper_text(df.loc[people, column]) for column in columns]
    filed = list(zip(*boxes, strict=True))
    read = {key: read_name(*key) for key in set(filed)}
    for position, column in enumerate(columns):
        df.loc[people, column] = pd.Series([read[key][position] or np.nan for key in filed], index=people, dtype=object)

    # A committee's name boxes are emptied with every non-person's at the end of the donor steps.
    committees = df["entity_type"].eq("COMMITTEE/PAC")
    df.loc[committees, "contributor_name"] = (
        df.loc[committees, "contributor_name"]
        .astype(str)
        .str.replace(_COMM_TAIL_RE, "", regex=True)
        .str.strip()
        .str.rstrip(",")
        .str.strip()
        .map(_remove_periods)
    )


def apply_name_corrections(df: pd.DataFrame, name_rules: dict[str, dict[str, NameRule]]) -> None:
    """Apply the reviewed names and types (read_contributor_name_rules): by filing first, then by exact name.

    A reviewed type names an organisation or a committee: it is matched as one and has no employer or occupation.
    """
    by_name = df["contributor_name"].map(name_rules["exact_name"])
    rules = df["sub_id"].astype(str).map(name_rules["sub_id"]).combine_first(by_name).dropna()

    corrected = rules.map(lambda rule: rule.name)
    new_names = corrected[corrected.ne(df.loc[rules.index, "contributor_name"])]
    df.loc[new_names.index, "contributor_name"] = new_names
    # A person's corrected LAST, FIRST also fills the two name columns.
    is_person = df.loc[new_names.index, "entity_type"].eq("INDIVIDUAL")
    people = new_names[is_person & new_names.str.contains(",", regex=False)]
    parts = people.str.split(",", n=1)
    df.loc[people.index, "contributor_last_name"] = parts.str[0].str.strip()
    df.loc[people.index, "contributor_first_name"] = parts.str[1].str.strip()

    kinds = rules.map(lambda rule: rule.entity_type)
    kinds = kinds[kinds.ne("")]
    set_entity_types(df, kinds)
    df.loc[kinds.index, ["contributor_employer", "contributor_occupation"]] = np.nan
