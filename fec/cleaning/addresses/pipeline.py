"""Clean the addresses of every filing.

Steps, in order (clean_addresses):
    0. mark_foreign            a filing abroad (filed state ZZ, or a foreign row of address_rules.csv) takes the
                               state ZZ and no ZIP; the steps below read the US filings only, so a filing abroad
                               keeps its street and city as filed
    1. standardize_addresses   USPS standard form of street, unit, city, state and ZIP
    2. clear_non_street        a street line that holds the filer's own name, a placeholder in either line
    3. _clean_zips             five-digit US ZIP codes
    4. apply_address_rules     reviewed corrections (data/rules/address_rules.csv)
    5. unify_state, settle_state_and_zip, unify_street_types, unify_street_spacing, align_place,
       settle_zip_by_city, unify_units
                               one spelling per filed name and place, before matching (donor_addresses.py); a
                               ZIP that is no USPS ZIP of the filed city takes the house's own ZIP of that city
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from fec.cleaning.addresses.address_rules import apply_address_rules
from fec.cleaning.addresses.donor_addresses import (
    align_place,
    settle_state_and_zip,
    settle_zip_by_city,
    unify_state,
    unify_street_spacing,
    unify_street_types,
    unify_units,
)
from fec.cleaning.addresses.standard_form import clear_non_street, five_digit_zip, standardize_addresses
from fec.common.places import FOREIGN_STATE_CODE, is_abroad


def clean_addresses(df: pd.DataFrame, address_rules: pd.DataFrame, foreign_filings: frozenset[str]) -> pd.DataFrame:
    """Mark the filings abroad, then clean every US address: standard form, ZIPs, rules and alignment."""
    abroad = mark_foreign(df, foreign_filings)
    home = df.loc[~abroad].copy()
    standardize_addresses(home)
    clear_non_street(home)
    _clean_zips(home)
    apply_address_rules(home, address_rules)
    unify_state(home)
    settle_state_and_zip(home)
    unify_street_types(home)
    unify_street_spacing(home)
    align_place(home)
    settle_zip_by_city(home)
    unify_units(home)
    return pd.concat([home, df.loc[abroad]]).loc[df.index]


def mark_foreign(df: pd.DataFrame, foreign_filings: frozenset[str]) -> pd.Series:
    """Give a filing abroad the FEC's state code ZZ and no ZIP, and return which filings are abroad.

    Abroad is a filing filed with the state ZZ, or one a foreign row of address_rules.csv names (filed with a US
    state, as Toronto, OH). A foreign postcode is no US ZIP; the filed state and postcode stay in data/raw.
    """
    abroad = is_abroad(df) | df["sub_id"].astype(str).isin(foreign_filings)
    df.loc[abroad, "contributor_state"] = FOREIGN_STATE_CODE
    # Text with NaN for no ZIP, the type _clean_zips gives the US ZIPs, so both parts join as one column.
    df["contributor_zip"] = df["contributor_zip"].mask(abroad).astype("str")
    return abroad


def _clean_zips(df: pd.DataFrame) -> None:
    five = df["contributor_zip"].astype(str).map(five_digit_zip, na_action="ignore")
    # ZIPs below 00501 are unassigned typos.
    five[five < "00501"] = np.nan
    df["contributor_zip"] = five
