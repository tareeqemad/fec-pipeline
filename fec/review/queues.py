"""Read what the last clean.py run left to decide: new occupations, company spellings, held filings."""

from __future__ import annotations

import json
import subprocess
from functools import lru_cache
from pathlib import Path

import pandas as pd

from fec.common import settings
from fec.common.files import read_pipeline_csv, read_rows

FILER_COLUMNS = ["contributor_name", "contributor_city", "contributor_state", "contributor_occupation"]


@lru_cache(maxsize=1)
def _read_filings(path: Path, modified: float) -> pd.DataFrame:
    # `modified` is part of the cache key: a new cleaned file is read again.
    return read_pipeline_csv(path).fillna("")


def read_filings() -> pd.DataFrame:
    """Return the cleaned filings, read once for each version of the file."""
    path = settings.CLEANED_CSV
    return _read_filings(path, path.stat().st_mtime)


def _read_report(name: str) -> list[dict]:
    path = settings.REPORTS_DIR / name
    return read_rows(path) if path.exists() else []


def read_new_occupations() -> list[dict]:
    """Return the occupations the category table does not list yet, the most filed first."""
    listed = {row["occupation"] for row in read_rows(settings.OCCUPATION_CATEGORIES_CSV)}
    waiting = [row for row in _read_report("new_occupations.csv") if row["contributor_occupation"] not in listed]
    occupations = [
        {
            "occupation": row["contributor_occupation"],
            "suggested_category": row["occupation_category"],
            "filings": int(row["rows"]),
        }
        for row in waiting
    ]
    return sorted(occupations, key=lambda occupation: -occupation["filings"])


def _decided_employer_names() -> set[str]:
    joined = {row["variant"].strip().upper() for row in read_rows(settings.EMPLOYER_NAME_RULES_CSV)}
    kept_apart = {row["employer"] for row in read_rows(settings.EMPLOYER_NAMES_KEPT_APART_CSV)}
    return joined | kept_apart


def _filers_of(employer: str, filings: pd.DataFrame) -> list[dict]:
    """Return who files this employer name: the reviewer must read them before joining two names."""
    people = filings[filings["contributor_employer"].eq(employer) & filings["entity_type"].eq("INDIVIDUAL")]
    filers = people.groupby(FILER_COLUMNS).size().reset_index(name="filings")
    return filers.sort_values("filings", ascending=False).head(8).to_dict("records")


def read_employer_spelling_groups() -> list[dict]:
    """Return the groups of company names that may be one company and that no reviewed row has decided."""
    decided = _decided_employer_names()
    groups: dict[str, list[dict]] = {}
    for row in _read_report("employer_spellings.csv"):
        if row["employer"] not in decided:
            groups.setdefault(row["maybe_one_company"], []).append(row)

    filings = read_filings()
    waiting = []
    for key, rows in groups.items():
        # One name left alone has nothing to be joined with.
        if len(rows) < 2:
            continue
        names = [
            {
                "employer": row["employer"],
                "filings": int(row["filings"]),
                "donors": int(row["donors"]),
                "filers": _filers_of(row["employer"], filings),
            }
            for row in rows
        ]
        waiting.append({"maybe_one_company": key, "apart_by": rows[0]["apart_by"], "names": names})
    return waiting


def _hold_reasons() -> dict[str, str]:
    """Return why each held name is held, from the reviewed identity rules."""
    return {
        row["name_a"]: row["note"] or row["evidence"]
        for row in read_rows(settings.RULES_DIR / "donor_identity_rules.csv")
        if row["action"].startswith("hold")
    }


def read_held_filings() -> list[dict]:
    """Return the filings that count toward nobody, one entry per held name, the largest amount first."""
    filings = read_filings()
    held = filings[filings["identity_status"].ne("confirmed")].copy()
    held["amount"] = pd.to_numeric(held["contribution_receipt_amount"])
    reasons = _hold_reasons()
    entries = []
    for name, group in held.groupby("contributor_name"):
        first = group.iloc[0]
        entries.append(
            {
                "name": name,
                "status": first["identity_status"],
                "city": first["contributor_city"],
                "state": first["contributor_state"],
                "filings": len(group),
                "total": round(float(group["amount"].sum()), 2),
                "first_date": str(group["contribution_receipt_date"].min())[:10],
                "last_date": str(group["contribution_receipt_date"].max())[:10],
                "reason": reasons.get(name, ""),
            }
        )
    return sorted(entries, key=lambda entry: -entry["total"])


def read_quality_checks() -> dict:
    """Return the result of the quality checks of the last run, or an empty result before any run."""
    path = settings.REPORTS_DIR / "quality_gates.json"
    if not path.exists():
        return {"passed": None, "rows": 0, "issues": [], "stage": ""}
    checks = json.loads(path.read_text(encoding="utf-8"))
    return {key: checks.get(key) for key in ("passed", "rows", "issues", "stage")}


def read_unsaved_rule_files() -> list[str]:
    """Return the rule files changed since the last commit: decisions that still need clean.py and a commit."""
    answer = subprocess.run(
        ["git", "status", "--short", "--", "data/rules", "data/config"],
        cwd=settings.PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    return [line[3:] for line in answer.stdout.splitlines() if line.strip()]
