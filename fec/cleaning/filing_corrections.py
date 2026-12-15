"""Reviewed corrections of the work cells of single filings, by FEC sub_id (filing_corrections.csv).

A row may also give the previous employer of the donor of its filing, read by resolve_employers
(fec/cleaning/work/previous_employer.py).

A filled cell replaces the filing's value and [CLEAR] empties it. An address is corrected by a row of
address_rules.csv (match_sub_id names one filing), read where the addresses are cleaned. The corrections are
written once, after donors are matched and their steps have run: a correction never changes who the donor is, and
no later step writes over it.
"""

import numpy as np
import pandas as pd

from fec.cleaning.work.company_evidence import WorkRules
from fec.cleaning.work.company_names import CompanyNames, reviewed_employer_name
from fec.cleaning.work.occupations import Occupations, categorize_occupations, read_occupation
from fec.common.files import CLEAR
from fec.vocabulary.work_words import STATUS_WORDS

# The cells written as the row gives them; the category is written here too, and the previous employer by
# resolve_employers.
_WRITTEN_HERE = ["contributor_employer", "contributor_occupation"]


def _review_employer_name(name: str, company_names: CompanyNames) -> str:
    if name and name.upper() != CLEAR:
        return reviewed_employer_name(name, company_names)
    return name


def _read_occupation(occupation: str, occupations: Occupations) -> str:
    if occupation and occupation.upper() != CLEAR:
        return read_occupation(occupation, occupations)
    return occupation


def build_filing_corrections(rows: list[dict], work: WorkRules) -> pd.DataFrame:
    """Read filing_corrections.csv by sub_id; a reviewed employer and occupation are read as filed ones are."""
    columns = ["sub_id", *_WRITTEN_HERE, "occupation_category"]
    corrections = pd.DataFrame(rows, columns=columns, dtype=object).set_index("sub_id")
    corrections["contributor_employer"] = corrections["contributor_employer"].map(
        lambda name: _review_employer_name(name, work.company_names)
    )
    # A reviewed occupation is read in occupations.csv as a filed one is.
    corrections["contributor_occupation"] = corrections["contributor_occupation"].map(
        lambda occupation: _read_occupation(occupation, work.occupations)
    )
    return corrections


def apply_filing_corrections(df: pd.DataFrame, corrections: pd.DataFrame, categories: dict[str, str]) -> None:
    """Write the reviewed employer, occupation and category of each filing (build_filing_corrections).

    A corrected occupation takes its own category, unless the row gives the filing a category.
    """
    sub_ids = df["sub_id"].astype(str).str.strip()
    for column in _WRITTEN_HERE:
        cells = corrections.loc[corrections[column].ne(""), column]
        found = sub_ids[sub_ids.isin(cells.index)].map(cells)
        df.loc[found.index, column] = found.where(found.str.upper().ne(CLEAR), np.nan)
        if column == "contributor_employer":
            _set_work_status(df, found.index)
        if column == "contributor_occupation":
            occupation = df.loc[found.index, column]
            df.loc[found.index, "occupation_category"] = categorize_occupations(occupation, categories)
    reviewed = corrections.loc[corrections["occupation_category"].ne(""), "occupation_category"]
    found = sub_ids[sub_ids.isin(reviewed.index)].map(reviewed)
    df.loc[found.index, "occupation_category"] = found


def _set_work_status(df: pd.DataFrame, corrected: pd.Index) -> None:
    # A reviewed employer decides the work status too: a status it writes (SELF-EMPLOYED) leaves the box for the
    # status column, as in read_work; a company or [CLEAR] leaves no status.
    employer = df.loc[corrected, "contributor_employer"]
    is_status = employer.isin(STATUS_WORDS)
    df.loc[corrected, "_work_status"] = employer.where(is_status, "")
    df.loc[corrected[is_status.to_numpy()], "contributor_employer"] = np.nan
