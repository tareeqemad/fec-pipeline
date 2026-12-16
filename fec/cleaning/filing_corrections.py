"""Reviewed corrections of the work boxes of single filings, by FEC sub_id (filing_corrections.csv).

They are written first, on the filed cells, before anything reads the boxes: a corrected employer or occupation is
then read as a filed one is, and nothing later writes over it. A filled cell replaces the filed text and [CLEAR]
empties it. A row's occupation_category is the category of that filing (read_work), and its previous_employer the
previous employer of the donor of that filing (resolve_employers). An address is corrected by a row of
address_rules.csv.
"""

import pandas as pd

from fec.common.files import CLEAR

_FILED_BOXES = ["contributor_employer", "contributor_occupation"]


def build_filing_corrections(rows: list[dict]) -> pd.DataFrame:
    """Read the rows of filing_corrections.csv by sub_id."""
    columns = ["sub_id", *_FILED_BOXES, "occupation_category"]
    return pd.DataFrame(rows, columns=columns, dtype=object).set_index("sub_id")


def reviewed_categories(corrections: pd.DataFrame) -> pd.Series:
    """Return the category a row gives its filing, by sub_id."""
    return corrections.loc[corrections["occupation_category"].ne(""), "occupation_category"]


def apply_filing_corrections(df: pd.DataFrame, corrections: pd.DataFrame) -> None:
    """Write the reviewed employer and occupation box of each filing a row names, as if it had been filed so."""
    sub_ids = df["sub_id"].astype(str).str.strip()
    for column in _FILED_BOXES:
        cells = corrections.loc[corrections[column].ne(""), column]
        found = sub_ids[sub_ids.isin(cells.index)].map(cells)
        df.loc[found.index, column] = found.where(found.str.upper().ne(CLEAR), pd.NA)
