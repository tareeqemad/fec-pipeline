"""Clean the addresses of every filing.

Steps, in order (clean_addresses):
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


def clean_addresses(df: pd.DataFrame, address_rules: pd.DataFrame, foreign_filings: frozenset[str]) -> pd.DataFrame:
    """USPS standard form, own-name streets cleared, ZIPs checked, rules and alignment applied."""
    standardize_addresses(df, foreign_filings)
    clear_non_street(df)
    _clean_zips(df)
    apply_address_rules(df, address_rules)
    unify_state(df)
    settle_state_and_zip(df)
    unify_street_types(df)
    unify_street_spacing(df)
    align_place(df)
    settle_zip_by_city(df)
    unify_units(df)
    return df


def _clean_zips(df: pd.DataFrame) -> None:
    five = df["contributor_zip"].astype(str).map(five_digit_zip, na_action="ignore")
    # ZIPs below 00501 are unassigned typos.
    five[five < "00501"] = np.nan
    df["contributor_zip"] = five
