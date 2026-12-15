"""Foreign addresses: the street and the city as filed, the FEC's state code ZZ and no ZIP.

One rule for every filing abroad (2026-12-15): a foreign postcode is not a US ZIP and a foreign address has no US
state, so neither may answer a search by ZIP, state or distance. The filed postcode and state stay in the raw file.
"""

import re

import numpy as np
import pandas as pd

from fec.common.settings import RULES_DIR
from fec.common.text import upper_text
from fec.vocabulary.geography import AMBIGUOUS_CITIES
from fec.vocabulary.tables import ordered_words, read_rows, words

ADDRESS_FIELDS = tuple(f"contributor_{field}" for field in ("street_1", "street_2", "city", "state", "zip"))
# A country as the last word(s), not inside street names.
_COUNTRY_TAIL_RE = re.compile(
    r"(?:^|,\s*|\s)(?:" + "|".join(re.escape(country) for country in ordered_words("foreign_country_names")) + r")\.?$"
)
# Foreign localities without US namesakes, kept in two lists.
_FOREIGN_CITIES = words("foreign_cities_no_us_state") | words("more_foreign_cities")
# The FEC's state code for an address abroad.
FOREIGN_STATE_CODE = ordered_words("foreign_state_code")[0]
# Single filings abroad that look like US places, each reviewed by hand.
_REVIEWED_FOREIGN_SUB_IDS = {row["sub_id"] for row in read_rows(RULES_DIR / "foreign_filings.csv")}


def foreign_address_mask(df: pd.DataFrame) -> pd.Series:
    """Mark the rows whose filed address is outside the US: these are kept as filed."""
    city = upper_text(df["contributor_city"])
    state = upper_text(df["contributor_state"])
    mask = city.isin(_FOREIGN_CITIES) | state.eq(FOREIGN_STATE_CODE)
    for name, valid_states in AMBIGUOUS_CITIES.items():
        mask |= city.eq(name) & ~state.isin(valid_states)
    mask |= upper_text(df["sub_id"]).isin(_REVIEWED_FOREIGN_SUB_IDS)
    for column in ("contributor_city", "contributor_street_1", "contributor_street_2"):
        mask |= upper_text(df[column]).str.contains(_COUNTRY_TAIL_RE, na=False)
    return mask


def snapshot_foreign_addresses(df: pd.DataFrame) -> pd.DataFrame:
    """Raw address fields of the foreign rows, by sub_id."""
    foreign = df.loc[foreign_address_mask(df), ["sub_id", *ADDRESS_FIELDS]]
    return foreign.drop_duplicates("sub_id").set_index("sub_id")


def restore_foreign_addresses(df: pd.DataFrame, snapshot: pd.DataFrame) -> None:
    """Put the filed street and city back on the snapshotted rows; their state is ZZ and they have no ZIP."""
    rows = df["sub_id"].isin(snapshot.index)
    for field in ("contributor_street_1", "contributor_street_2", "contributor_city"):
        df.loc[rows, field] = df.loc[rows, "sub_id"].map(snapshot[field]).to_numpy()
    df.loc[rows, "contributor_state"] = FOREIGN_STATE_CODE
    df.loc[rows, "contributor_zip"] = np.nan
