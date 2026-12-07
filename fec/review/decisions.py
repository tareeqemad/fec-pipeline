"""Write one reviewed decision as a row of its rules file: checked first, then saved all or nothing."""

from __future__ import annotations

import csv
import io
from datetime import date
from pathlib import Path

from fec.cleaning.work.company_names import read_company_name_rules
from fec.common import settings
from fec.common.files import read_rows, replace_file
from fec.vocabulary.work_words import VALID_CATEGORIES

# A source shorter than this says nothing a later reader can check.
SHORTEST_SOURCE = 10


class DecisionError(ValueError):
    """A decision that cannot be saved, with the reason to show the reviewer."""


def _dated_source(source: str) -> str:
    source = " ".join(source.split())
    if len(source) < SHORTEST_SOURCE:
        raise DecisionError("Every decision needs its source: say what you read that proves it.")
    return f"reviewed {date.today().isoformat()}: {source}"


def _append_rows(path: Path, rows: list[list[str]]) -> str:
    """Add rows to a CSV file through a temporary file; return the text the file held before."""
    before = path.read_text(encoding="utf-8")
    added = io.StringIO()
    csv.writer(added, lineterminator="\n").writerows(rows)
    separator = "" if before.endswith("\n") else "\n"
    temporary = str(path) + ".tmp"
    Path(temporary).write_text(before + separator + added.getvalue(), encoding="utf-8")
    replace_file(temporary, str(path))
    return before


def save_occupation_category(occupation: str, category: str, source: str) -> None:
    """Give an occupation text its category in data/rules/occupation_categories.csv."""
    occupation = " ".join(occupation.upper().split())
    if not occupation:
        raise DecisionError("The occupation is empty.")
    if category not in VALID_CATEGORIES:
        raise DecisionError(f"{category!r} is not one of the categories.")
    path = settings.OCCUPATION_CATEGORIES_CSV
    if any(row["occupation"] == occupation for row in read_rows(path)):
        raise DecisionError(f"{occupation} already has a category.")
    _append_rows(path, [[occupation, category, _dated_source(source)]])


def join_employer_spellings(canonical: str, variants: list[str], source: str) -> None:
    """Say that the variants are spellings of the canonical company, in data/rules/employer_name_rules.csv."""
    canonical = canonical.strip().upper()
    variants = sorted({variant.strip().upper() for variant in variants} - {canonical, ""})
    if not canonical or not variants:
        raise DecisionError("Choose the name to keep and at least one other spelling of it.")
    existing = read_rows(settings.EMPLOYER_NAME_RULES_CSV)
    already = sorted({row["variant"].strip().upper() for row in existing} & set(variants))
    if already:
        raise DecisionError(f"A reviewed row already decides {', '.join(already)}.")
    if any(row["variant"].strip().upper() == canonical for row in existing):
        raise DecisionError(f"{canonical} is itself listed as a spelling of another name; keep that name instead.")

    dated = _dated_source(source)
    path = settings.EMPLOYER_NAME_RULES_CSV
    before = _append_rows(path, [[variant, canonical, dated, "spelling", ""] for variant in variants])
    try:
        # The pipeline's own reader refuses a file it could not use; a refused file is put back as it was.
        read_company_name_rules()
    except ValueError as error:
        path.write_text(before, encoding="utf-8")
        raise DecisionError(f"The rules file would not load: {error}") from error


def keep_employer_names_apart(maybe_one_company: str, employers: list[str], source: str) -> None:
    """Say that these names are different companies, in data/rules/employer_names_kept_apart.csv."""
    employers = sorted({employer.strip().upper() for employer in employers} - {""})
    if len(employers) < 2:
        raise DecisionError("Keeping apart needs at least two names.")
    path = settings.EMPLOYER_NAMES_KEPT_APART_CSV
    listed = {row["employer"] for row in read_rows(path)}
    new = [employer for employer in employers if employer not in listed]
    if not new:
        raise DecisionError("These names are already kept apart.")
    dated = _dated_source(source)
    _append_rows(path, [[maybe_one_company.strip().upper(), employer, dated] for employer in new])
