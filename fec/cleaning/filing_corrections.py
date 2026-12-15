"""Reviewed corrections of the work cells of single filings, by FEC sub_id (filing_corrections.csv).

A filled cell replaces the filing's value and [CLEAR] empties it. An address is corrected by a row of
address_rules.csv (match_sub_id names one filing), read where the addresses are cleaned. The corrections are
written once, after donors are matched and their steps have run: a correction never changes who the donor is, and
no later step writes over it.
"""

from pathlib import Path

import numpy as np
import pandas as pd

from fec.cleaning.work.company_names import CompanyNames, reviewed_employer_name
from fec.cleaning.work.occupation_categories import categorize_occupations
from fec.cleaning.work.work_fields import read_occupation_spelling
from fec.common.files import CLEAR
from fec.common.settings import FILING_CORRECTIONS_CSV
from fec.vocabulary.work_words import STATUS_WORDS, VALID_CATEGORIES

# Columns of the file that say about the row, not about the filing. The reviewed category is written by
# categorize_with_corrections, which recategorize_occupations runs right after the corrections.
_NOT_WRITTEN_HERE = ["note", "source", "occupation_category"]
_COLUMNS = {"sub_id", "contributor_employer", "contributor_occupation", *_NOT_WRITTEN_HERE}


def _review_employer_name(name: str, company_names: CompanyNames) -> str:
    if name and name.upper() != CLEAR:
        return reviewed_employer_name(name, company_names)
    return name


def _read_occupation(occupation: str) -> str:
    if occupation and occupation.upper() != CLEAR:
        return read_occupation_spelling(occupation)
    return occupation


def read_filing_corrections(company_names: CompanyNames, path: Path = FILING_CORRECTIONS_CSV) -> pd.DataFrame:
    """Read filing_corrections.csv by sub_id; a reviewed employer and occupation are read as filed ones are."""
    rows = pd.read_csv(path, dtype=str, keep_default_na=False)
    if set(rows.columns) != _COLUMNS:
        raise ValueError(f"filing_corrections.csv has the columns {sorted(_COLUMNS)}, not {sorted(rows.columns)}")
    rows = rows.apply(lambda column: column.str.strip()).set_index("sub_id")
    unknown = set(rows["occupation_category"]) - VALID_CATEGORIES - {""}
    if unknown:
        raise ValueError(f"Invalid manual occupation category: {sorted(unknown)}")
    rows["contributor_employer"] = rows["contributor_employer"].map(
        lambda name: _review_employer_name(name, company_names)
    )
    # A reviewed occupation is read as a filed one is: FOUNDER / CEO is FOUNDER/CEO.
    rows["contributor_occupation"] = rows["contributor_occupation"].map(_read_occupation)
    return rows


def apply_filing_corrections(df: pd.DataFrame, corrections: pd.DataFrame) -> None:
    """Write the reviewed cells of each filing (read_filing_corrections)."""
    sub_ids = df["sub_id"].astype(str).str.strip()
    for column in corrections.columns.drop(_NOT_WRITTEN_HERE):
        cells = corrections.loc[corrections[column].ne(""), column]
        found = sub_ids[sub_ids.isin(cells.index)].map(cells)
        df.loc[found.index, column] = found.where(found.str.upper().ne(CLEAR), np.nan)
        if column == "contributor_employer":
            _set_work_status(df, found.index)


def _set_work_status(df: pd.DataFrame, corrected: pd.Index) -> None:
    # A reviewed employer decides the work status too: a status it writes (SELF-EMPLOYED) leaves the box for the
    # status column, as in read_work; a company or [CLEAR] leaves no status.
    employer = df.loc[corrected, "contributor_employer"]
    is_status = employer.isin(STATUS_WORDS)
    df.loc[corrected, "_work_status"] = employer.where(is_status, "")
    df.loc[corrected[is_status.to_numpy()], "contributor_employer"] = np.nan


def categorize_with_corrections(df: pd.DataFrame, corrections: pd.DataFrame, categories: dict[str, str]) -> pd.Series:
    """Return the category of each occupation, a reviewed category for the filing first."""
    reviewed = corrections["occupation_category"]
    reviewed = df["sub_id"].astype(str).str.strip().map(reviewed[reviewed.ne("")])
    return categorize_occupations(df["contributor_occupation"], categories).where(reviewed.isna(), reviewed)
