"""Checks the cleaned data must pass before it is saved or loaded; each returns the filings that break it.

clean.py runs them before it writes the cleaned file, loader.py the same list before it touches the database. Each
holds what a new filing, a reviewed row or a reference table can break: a step that sets a value by construction is
not checked again here. A check needing a column the file does not hold fails.
"""

import csv
from pathlib import Path

import pandas as pd

from fec.cleaning.work.work_fields import MISSING_VALUES, STATUS_WORDS
from fec.common.columns import RULE_SUB_ID_COLUMNS
from fec.common.committees import read_committees
from fec.common.settings import RULES_DIR
from fec.common.text import stripped_text
from fec.rules import rule_paths


def _find_not_a_unique_number(df: pd.DataFrame) -> pd.Series:
    return ~stripped_text(df["sub_id"]).str.fullmatch(r"\d+") | df["sub_id"].duplicated()


def _find_unreadable_amount(df: pd.DataFrame) -> pd.Series:
    return pd.to_numeric(df["contribution_receipt_amount"], errors="coerce").isna()


def _find_unreadable_period(df: pd.DataFrame) -> pd.Series:
    return pd.to_numeric(df["two_year_transaction_period"], errors="coerce").isna()


def _find_unreadable_date(df: pd.DataFrame) -> pd.Series:
    return pd.to_datetime(df["contribution_receipt_date"], errors="coerce").isna()


def _find_dated_ahead(df: pd.DataFrame) -> pd.Series:
    dates = pd.to_datetime(df["contribution_receipt_date"], errors="coerce")
    return dates > pd.Timestamp.now() + pd.Timedelta(days=60)


def _find_unknown_committee(df: pd.DataFrame) -> pd.Series:
    known = {committee["committee_short"] for committee in read_committees() if committee["committee_short"]}
    return ~stripped_text(df["recipient_committee"]).isin(known)


def _find_odd_name_characters(df: pd.DataFrame) -> pd.Series:
    names = stripped_text(df["contributor_first_name"]) + " " + stripped_text(df["contributor_last_name"])
    return names.str.contains(r"[`;\[\]@]")


def _find_not_an_employer(df: pd.DataFrame) -> pd.Series:
    # A company row of employer_rules.csv, or a status text no row of occupations.csv reads, can name a status.
    no_company = (STATUS_WORDS | MISSING_VALUES) - {""}
    current, previous = stripped_text(df["contributor_employer"]), stripped_text(df["previous_employer"])
    return df["entity_type"].eq("INDIVIDUAL") & (current.isin(no_company) | previous.isin(no_company))


# What must hold, and the filings that break it.
CHECKS = (
    ("sub_id is a unique number", _find_not_a_unique_number),
    ("transaction_id is unique", lambda df: df["transaction_id"].duplicated()),
    ("every contribution has a readable amount", _find_unreadable_amount),
    ("every contribution has a readable date", _find_unreadable_date),
    ("no contribution is dated more than 60 days ahead", _find_dated_ahead),
    ("every two-year period is a number", _find_unreadable_period),
    ("the recipient is a committee of data/reference/committees.csv", _find_unknown_committee),
    ("no name holds ` ; [ ] or @", _find_odd_name_characters),
    ("an employer or previous employer is not a work status or no answer", _find_not_an_employer),
)


def rule_rows_naming_no_filing(sub_ids: pd.Series, rules_dir: Path = RULES_DIR) -> list[str]:
    """Return the place of each rule row whose sub_id (a column of RULE_SUB_ID_COLUMNS) names none of these filings."""
    filed = set(stripped_text(sub_ids))
    places = []
    for path in rule_paths(rules_dir):
        with open(path, encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                for column, value in row.items():
                    if column in RULE_SUB_ID_COLUMNS and value.strip() and value.strip() not in filed:
                        places.append(f"{path.name} line {reader.line_num}: {column} {value.strip()}")
    return places


def run_quality_gates(df: pd.DataFrame, rules_dir: Path = RULES_DIR) -> dict:
    """Run every check: {'passed', 'rows', 'checks': {what must hold: filings that break it}, 'issues'}.

    Last, every sub_id a row of rules_dir names must be a filing: a row whose filing the FEC replaced or dropped
    stops the run with its file and line.
    """
    checks, issues = {}, []
    for must_hold, breaking in CHECKS:
        try:
            count = int(breaking(df).sum())
        except KeyError as missing:
            checks[must_hold] = f"failed: no column {missing}"
            issues.append(f"{must_hold}: the file has no column {missing}")
            continue
        checks[must_hold] = count
        if count:
            issues.append(f"{must_hold}: {count:,} filing(s) do not")
    gone = rule_rows_naming_no_filing(df["sub_id"], rules_dir)
    checks["every sub_id a rule names is a filing"] = len(gone)
    issues += [f"a rule names a sub_id that is not a filing, {place}" for place in gone]
    return {"passed": not issues, "rows": len(df), "checks": checks, "issues": issues}
