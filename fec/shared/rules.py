"""Read and check the files of reviewed decisions."""

import csv
import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import pandas as pd

from fec.shared import paths, word_lists

logger = logging.getLogger(__name__)

CLEAR = "[CLEAR]"
RULE_SUB_ID_COLUMNS = ("sub_id", "anchor_sub_id", "match_sub_id", "sub_id_a", "sub_id_b")
# Every category an occupation can take.
_VALID_CATEGORIES = word_lists.get_words("category_names")

_IDENTITY_RULE_COLUMNS = (
    "action",
    "group",
    "sub_id_a",
    "sub_id_b",
    "name_a",
    "name_b",
    "city_a",
    "state_a",
    "zip_a",
    "city_b",
    "state_b",
    "zip_b",
    "evidence",
    "review_status",
    "reviewed_at",
    "source",
    "note",
    "sub_id",
    "street_a",
    "canonical_name",
    "anchor_sub_id",
    "entity_type",
)
_SEPARATE_CASE = ("name_a", "name_b", "city_a", "state_a", "zip_a", "city_b", "state_b", "zip_b")
_ADDRESS_RULE_COLUMNS = (
    "action",
    "match_street",
    "match_state",
    "match_zip",
    "match_unit",
    "match_sub_id",
    "street",
    "unit",
    "city",
    "state",
    "zip",
    "other_street",
    "other_zip",
    "anchor_sub_id",
    "source",
)
_FIX_CASE = ("match_street", "match_state", "match_zip", "match_unit", "match_sub_id")
_LEFT_AS_FILED_CASE = ("street", "city", "state", "zip", "other_street", "other_zip", "anchor_sub_id")
_CORRECTION_COLUMNS = (
    "sub_id",
    "name",
    "contributor_employer",
    "contributor_occupation",
    "occupation_category",
    "previous_employer",
    "note",
    "source",
)


# The cells one action fills and those naming its case.
@dataclass(frozen=True)
class _Action:
    fills: tuple[str, ...]
    case: tuple[str, ...]


_REVIEWED = ("review_status", "reviewed_at")
_COMMITTEE_FIELDS = ("sub_id", "transaction_id", "recipient_id", "date", "amount", "committee_id", "evidence_id")
RULE_FILES = {
    "identity_rules.csv": (
        _IDENTITY_RULE_COLUMNS,
        {
            "merge_keys": _Action(("sub_id_a", "sub_id_b", *_REVIEWED), ("sub_id_a", "sub_id_b")),
            "separate": _Action(("name_a", "name_b", *_REVIEWED), _SEPARATE_CASE),
            "standalone": _Action(("sub_id", "group", *_REVIEWED), ("sub_id",)),
            "hold": _Action(("sub_id", "group", *_REVIEWED), ("sub_id",)),
            "hold_address": _Action(
                ("name_a", "street_a", "zip_a", "group", *_REVIEWED), ("name_a", "street_a", "zip_a")
            ),
            "donor_name": _Action(("anchor_sub_id", "canonical_name", *_REVIEWED), ("anchor_sub_id",)),
            "name_fix": _Action(("canonical_name",), ("sub_id", "name_a")),
        },
    ),
    "address_rules.csv": (
        _ADDRESS_RULE_COLUMNS,
        {
            "fix": _Action(("match_street", "match_state"), _FIX_CASE),
            "left_as_filed": _Action(("street", "zip"), _LEFT_AS_FILED_CASE),
            "foreign": _Action(("match_sub_id",), ("match_sub_id",)),
        },
    ),
    "employer_rules.csv": (
        ("variant", "canonical", "source", "action", "anchor_sub_id"),
        {
            action: _Action(("variant", "canonical"), ("variant", "canonical", "anchor_sub_id"))
            for action in ("rename", "spelling", "apart")
        },
    ),
    "filing_corrections.csv": (_CORRECTION_COLUMNS, {"": _Action(("sub_id",), ("sub_id",))}),
    "occupations.csv": (("text", "occupation", "status", "category", "source"), {"": _Action(("text",), ("text",))}),
    "committee_rules.csv": (
        ("action", *_COMMITTEE_FIELDS, "contributor_id", "reported_id", "source"),
        {role: _Action(_COMMITTEE_FIELDS, ("action", "sub_id")) for role in ("payer", "destination")},
    ),
}
# The values a cell may hold when it is filled.
_KNOWN_VALUES = {
    "identity_rules.csv": {
        "review_status": {"verified_fec", "verified_web", "proposed"},
        "entity_type": {"ORGANIZATION", "COMMITTEE/PAC"},
    },
    "filing_corrections.csv": {"occupation_category": _VALID_CATEGORIES},
    "occupations.csv": {"category": _VALID_CATEGORIES, "status": word_lists.STATUS_WORDS},
}
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


# Read every rule file, by file name.
def read_rule_files() -> dict[str, list[dict]]:
    return {path.name: read_rule_rows(path) for path in paths.RULE_FILE_PATHS}


# Read one rule file; stop on an invalid row.
def read_rule_rows(path: Path) -> list[dict]:
    name = path.name
    columns, actions = RULE_FILES[name]
    rows, decided = [], {}
    with open(path, encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if sorted(reader.fieldnames or ()) != sorted(columns):
            raise ValueError(f"{name} has the columns {reader.fieldnames}, not {list(columns)}")
        for filed in reader:
            where = f"{name} line {reader.line_num}"
            if None in filed or None in filed.values():
                raise ValueError(f"{where} does not have one cell per column")
            row = {column: value.strip() for column, value in filed.items()} | {"where": where}
            action = _check_row(name, row, actions)
            case = tuple((column, row[column].upper()) for column in action.case)
            if case in decided:
                raise ValueError(f"{where} decides the case of line {decided[case]} again: one decision is one row")
            decided[case] = reader.line_num
            rows.append(row)
    return rows


# Stop on a rule row that is not valid.
def _check_row(name: str, row: dict, actions: dict[str, _Action]) -> _Action:
    where = row["where"]
    action = actions.get(row.get("action", ""))
    if action is None:
        raise ValueError(f"{where} has the unknown action {row['action']!r}")
    empty = [column for column in [*action.fills, "source"] if not row[column]]
    if empty:
        raise ValueError(f"{where} leaves empty: {', '.join(empty)}")
    for column, known in _KNOWN_VALUES.get(name, {}).items():
        if row[column] and row[column] not in known:
            raise ValueError(f"{where} has the unknown {column} {row[column]!r}")
    if name == "occupations.csv" and not (row["occupation"] or row["status"] or row["category"]):
        raise ValueError(f"{where} gives the text no occupation, status or category")
    if row.get("review_status") == "proposed" and row["action"] != "merge_keys":
        raise ValueError(f"{where} is proposed: only a merge_keys row can wait as a proposal")
    if row.get("reviewed_at") and not _DATE_RE.fullmatch(row["reviewed_at"]):
        raise ValueError(f"{where} has a reviewed_at that is not YYYY-MM-DD")
    return action


# Bind committee evidence to the original transaction.
def matches_committee_review(decision: dict, row: Any, recipient: str, reported: str) -> bool:
    try:
        amount = Decimal(str(row.contribution_receipt_amount))
        return (
            decision["transaction_id"] == row.transaction_id
            and decision["recipient_id"] == recipient
            and decision["contributor_id"] == row.fec_contributor_id
            and decision["reported_id"] == reported
            and decision["date"] == str(row.contribution_receipt_date)[:10]
            and Decimal(decision["amount"]) == amount
        )
    except InvalidOperation:
        return False


# Return where each row names a sub_id, and that sub_id.
def find_named_filings(rows: dict[str, list[dict]]) -> tuple[tuple[str, str], ...]:
    return tuple(
        (f"{row['where']}: {column} {row[column]}", row[column])
        for file_rows in rows.values()
        for row in file_rows
        for column in RULE_SUB_ID_COLUMNS
        if row.get(column)
    )


# Return the rule rows naming a sub_id not filed.
def find_unmatched_rules(df: pd.DataFrame, named_filings: tuple[tuple[str, str], ...]) -> list[str]:
    filed = set(df["sub_id"])
    return [
        f"a rule names a sub_id that is not a filing, {place}" for place, sub_id in named_filings if sub_id not in filed
    ]


# Return the rule rows of one action, in file order.
def select_action_rows(rows: list[dict], action: str) -> list[dict]:
    return [row for row in rows if row["action"] == action]


# Give each donor their rule's value; stop when two differ.
def map_rules_to_donors(decided: Iterable[tuple[str, str]], donor_of: dict[str, str], what: str) -> dict[str, str]:
    found, missing = {}, []
    for sub_id, value in decided:
        donor = donor_of.get(sub_id)
        if not donor:
            missing.append(sub_id)
        elif found.setdefault(donor, value) != value:
            raise ValueError(
                f"Two {what} rules of one donor differ: {found[donor]!r}, and {value!r} at filing {sub_id}"
            )
    if missing:
        logger.warning("%s %s rules found no filing: %s", len(missing), what, ", ".join(missing[:5]))
    return found
