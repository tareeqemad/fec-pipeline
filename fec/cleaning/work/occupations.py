"""What an occupation text means, from data/rules/occupations.csv: its wording, the status it states, its category.

A text is read by lookup alone. A text with no row is shown as filed, with no category, and is listed in
data/reports/new_occupations.csv for a person (or categorize.py) to give it a row.
"""

from collections import defaultdict
from dataclasses import dataclass

import pandas as pd

from fec.common.files import CLEAR
from fec.common.text import upper_text


@dataclass(frozen=True)
class Occupations:
    """The rows of occupations.csv, by text."""

    # The wording shown for a text that reads otherwise (ATTY is ATTORNEY); '' when the text names no job.
    readings: dict[str, str]
    # The work status a text states (MYSELF is SELF-EMPLOYED).
    statuses: dict[str, str]
    # The category of each text that has one.
    categories: dict[str, str]


def build_occupations(rows: list[dict]) -> Occupations:
    """Read the rows of occupations.csv; stop on a wording that reads on, or on one job with two categories.

    So a text is read once: the wording a row gives is final, and every row showing one wording gives one category.
    """
    readings = {
        row["text"]: ("" if row["occupation"] == CLEAR else row["occupation"]) for row in rows if row["occupation"]
    }
    further = sorted(wording for wording in set(readings.values()) if readings.get(wording, wording) != wording)
    if further:
        raise ValueError(f"occupations.csv: these wordings are read again as another text: {further[:5]}")
    categories_of_job = defaultdict(set)
    for row in rows:
        shown = readings.get(row["text"], row["text"])
        if shown:
            categories_of_job[shown].add(row["category"])
    two = sorted(job for job, categories in categories_of_job.items() if len(categories) > 1)
    if two:
        raise ValueError(f"occupations.csv: these jobs have two categories: {two[:5]}")
    return Occupations(
        readings=readings,
        statuses={row["text"]: row["status"] for row in rows if row["status"]},
        categories={row["text"]: row["category"] for row in rows if row["category"]},
    )


def read_occupation(text: str, occupations: Occupations) -> str:
    """Return the wording shown for an occupation text: its row's, else the text as filed."""
    return occupations.readings.get(text, text)


def category_of(occupation: str, categories: dict[str, str]) -> str:
    """Return the category of an occupation; '' for a text with no row, NO OCCUPATION for an empty one.

    OTHER is a job that fits no category, so a text no person has read yet takes no category, not OTHER.
    """
    if not occupation:
        return "NO OCCUPATION"
    return categories.get(occupation, "")


def categorize_occupations(occupation_series: pd.Series, categories: dict[str, str]) -> pd.Series:
    """Return the category of each cleaned occupation; an empty one is read as the text ''."""
    occupations = upper_text(occupation_series)
    found = {text: category_of(text, categories) for text in occupations.unique()}
    return occupations.map(found).astype(object)
