"""Foreign addresses: the street and the city as filed, the FEC's state code ZZ and no ZIP.

One rule for every filing abroad (2026-12-15): a foreign postcode is not a US ZIP and a foreign address has no US
state, so neither may answer a search by ZIP, state or distance. The filed postcode and state stay in the raw file.
"""

import re
from pathlib import Path

import numpy as np
import pandas as pd

from fec.common.files import read_rows
from fec.common.places import AMBIGUOUS_CITIES
from fec.common.settings import FOREIGN_FILINGS_CSV
from fec.common.text import upper_text
from fec.common.words import ordered_words, words

ADDRESS_FIELDS = tuple(f"contributor_{field}" for field in ("street_1", "street_2", "city", "state", "zip"))
# A country as the last word(s), not inside street names.
_COUNTRY_TAIL_RE = re.compile(
    r"(?:^|,\s*|\s)(?:" + "|".join(re.escape(country) for country in ordered_words("foreign_country_names")) + r")\.?$"
)
# Foreign localities without US namesakes.
_FOREIGN_CITIES = words("foreign_cities")
# The FEC's state code for an address abroad.
FOREIGN_STATE_CODE = ordered_words("foreign_state_code")[0]


def read_foreign_filings(path: Path = FOREIGN_FILINGS_CSV) -> frozenset[str]:
    """Read foreign_filings.csv: the sub_ids of single filings abroad that look like US places, each reviewed."""
    return frozenset(row["sub_id"] for row in read_rows(path))


def foreign_address_mask(df: pd.DataFrame, foreign_filings: frozenset[str]) -> pd.Series:
    """Mark the rows whose filed address is outside the US (or a reviewed filing abroad): these are kept as filed."""
    city = upper_text(df["contributor_city"])
    state = upper_text(df["contributor_state"])
    mask = city.isin(_FOREIGN_CITIES) | state.eq(FOREIGN_STATE_CODE)
    for name, valid_states in AMBIGUOUS_CITIES.items():
        mask |= city.eq(name) & ~state.isin(valid_states)
    mask |= upper_text(df["sub_id"]).isin(foreign_filings)
    for column in ("contributor_city", "contributor_street_1", "contributor_street_2"):
        mask |= upper_text(df[column]).str.contains(_COUNTRY_TAIL_RE, na=False)
    return mask


def snapshot_foreign_addresses(df: pd.DataFrame, foreign_filings: frozenset[str]) -> pd.DataFrame:
    """Raw address fields of the foreign rows, by sub_id."""
    foreign = df.loc[foreign_address_mask(df, foreign_filings), ["sub_id", *ADDRESS_FIELDS]]
    return foreign.drop_duplicates("sub_id").set_index("sub_id")


def restore_foreign_addresses(df: pd.DataFrame, snapshot: pd.DataFrame) -> None:
    """Put the filed street and city back on the snapshotted rows; their state is ZZ and they have no ZIP."""
    rows = df["sub_id"].isin(snapshot.index)
    for field in ("contributor_street_1", "contributor_street_2", "contributor_city"):
        df.loc[rows, field] = df.loc[rows, "sub_id"].map(snapshot[field]).to_numpy()
    df.loc[rows, "contributor_state"] = FOREIGN_STATE_CODE
    df.loc[rows, "contributor_zip"] = np.nan
