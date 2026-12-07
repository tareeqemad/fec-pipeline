"""Clean the addresses of every filing.

Steps, in order (clean_addresses):
    1. standardize_addresses   USPS standard form of street, unit, city, state and ZIP
    2. clear_non_street        a street box that holds the filer's own name or a placeholder
    3. _clean_zips             five-digit US ZIP codes
    4. apply_address_rules     reviewed corrections (data/rules/address_rules.csv)
    5. unify_state, settle_state_and_zip, unify_street_types, unify_street_spacing, align_place, unify_units
                               one spelling per donor and place (donor_addresses.py)
    6. apply_address_rules     the city-only rules again, after the alignment
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from fec.cleaning.addresses.address_rules import apply_address_rules
from fec.cleaning.addresses.donor_addresses import (
    align_place,
    five_digit_zip,
    settle_state_and_zip,
    unify_state,
    unify_street_spacing,
    unify_street_types,
    unify_units,
)
from fec.cleaning.addresses.standard_form import clear_non_street, standardize_addresses


def clean_addresses(df: pd.DataFrame) -> pd.DataFrame:
    """USPS standard form, own-name streets cleared, ZIPs checked, rules and alignment applied."""
    standardize_addresses(df)
    clear_non_street(df)
    _clean_zips(df)
    apply_address_rules(df, city_only=False)
    unify_state(df)
    settle_state_and_zip(df)
    unify_street_types(df)
    unify_street_spacing(df)
    align_place(df)
    unify_units(df)
    apply_address_rules(df, city_only=True)
    return df


def _clean_zips(df: pd.DataFrame) -> None:
    five = df["contributor_zip"].astype(str).map(five_digit_zip, na_action="ignore")
    # ZIPs below 00501 are unassigned typos.
    five[five < "00501"] = np.nan
    df["contributor_zip"] = five
