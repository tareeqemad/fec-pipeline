"""One reading of a contributor's name, and the reviewed corrections to it."""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

from fec.common.files import read_rows
from fec.common.settings import CONTRIBUTOR_NAME_RULES_CSV
from fec.common.text import upper_text
from fec.vocabulary.tables import words

RULE_TYPES = ("exact_name", "sub_id", "committee_name")
# Trailing junk on committee names, but not a legal form or a generation alone: ACME, INC.
_KEPT_TAILS = "|".join(sorted(words("committee_tail_kept")))
_COMM_TAIL_RE = re.compile(r",\s+(?!(?:" + _KEPT_TAILS + r")\s*$)[A-Z][A-Z.\s]{0,30}$")


def _add_name_rule(rules: dict[str, dict], number: int, row: dict[str, str]) -> None:
    columns = ("rule_type", "sub_id", "raw_value", "corrected_value", "source")
    rule_type, sub_id, raw, corrected, source = ((row.get(column) or "").strip() for column in columns)
    if rule_type not in RULE_TYPES:
        raise ValueError(f"Invalid name rule type on row {number}: {rule_type}")
    # A sub_id rule names its filing in the sub_id column; the others name the text as filed.
    key = sub_id if rule_type == "sub_id" else raw
    if not key or not corrected or not source:
        raise ValueError(f"Invalid name rule on row {number}")
    if key in rules[rule_type]:
        raise ValueError(f"Duplicate {rule_type} rule on row {number}: {key}")
    rules[rule_type][key] = corrected


def read_contributor_name_rules(path: Path = CONTRIBUTOR_NAME_RULES_CSV) -> dict[str, dict[str, str]]:
    """Read contributor_name_rules.csv: per type, the filed name, sub_id or committee name, and what it becomes."""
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
    """Remove backticks, semicolons, stray dots, collapse double commas."""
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
    df["contributor_first_name"] = (
        df["contributor_first_name"]
        .astype("string")
        .str.replace("[`;]", "", regex=True)
        .str.replace(r"^\.+\s*", "", regex=True)
        .str.strip()
        .replace("", pd.NA)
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


def clean_names(df: pd.DataFrame, committee_names: dict[str, str]) -> None:
    """Read every person's name once; committees have no first or last name, and a reviewed committee name wins."""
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
        .replace(committee_names)
        .map(_remove_periods)
    )


def apply_name_corrections(df: pd.DataFrame, name_rules: dict[str, dict[str, str]]) -> None:
    """Apply the reviewed name corrections (read_contributor_name_rules): by filing first, then by exact name."""
    by_name = df["contributor_name"].map(name_rules["exact_name"])
    corrected = df["sub_id"].astype(str).map(name_rules["sub_id"]).combine_first(by_name)

    changed = corrected.notna() & corrected.ne(df["contributor_name"])
    new_names = corrected[changed].astype(str)
    df.loc[new_names.index, "contributor_name"] = new_names
    # A person's corrected LAST, FIRST also fills the two name columns.
    is_person = df.loc[new_names.index, "entity_type"].eq("INDIVIDUAL")
    people = new_names[is_person & new_names.str.contains(",", regex=False)]
    parts = people.str.split(",", n=1)
    df.loc[people.index, "contributor_last_name"] = parts.str[0].str.strip()
    df.loc[people.index, "contributor_first_name"] = parts.str[1].str.strip()
