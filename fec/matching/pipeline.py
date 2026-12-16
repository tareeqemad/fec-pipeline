"""Give every person one donor key and make each donor's filings consistent.

Steps, in the order the code runs them:
    identify_donors
        1. held_groups                  the filings a reviewed rule holds, read once: they are not matched
        2. match_donors                 one name in one ZIP5 is a profile (proof.py); find candidate name pairs,
                                        then join them on proof, strongest first: a shared street, ZIP5,
                                        employer, unless a middle name, a JR/SR or a separate row stops it; then
                                        the reviewed merges join the donors of their two filings (phases.py)
        3. apply_donor_key              write the key on every matched filing, committee and organisation;
                                        the pairs left apart go in _unproven_with and the pairs joined on an
                                        employer alone in _employer_join_with, for
                                        data/reports/identity_proposals.csv (proposals.py)
        4. keep_earlier_keys            reuse last month's keys (data/cache/donor_keys.csv): it names groups only
        5. hold_unproven_filings        filings whose owner is not proven count toward nobody
        6. validate_donors              stop if a JR and a SR, or a reviewed separation, were joined
    standardize_donors
        1. name_donors                  one surname and given name per donor, or the reviewed name of a donor who
                                        files two forms of it (a donor_name row, by a filing)
        2. apply_donor_company_rows     the reviewed company rows of one donor (those for everyone were read with
                                        the filing)
        3. align_donor_addresses        one spelling of one house: its ZIP, street, unit and city
        4. the person columns of a committee or an organisation are emptied
"""

import numpy as np
import pandas as pd

from fec.cleaning.addresses.donor_addresses import align_donor_addresses
from fec.cleaning.work.company_names import apply_donor_company_rows
from fec.common.log import get_logger
from fec.matching.donor_keys import (
    apply_donor_key,
    held_groups,
    hold_unproven_filings,
    keep_earlier_keys,
    validate_donors,
)
from fec.matching.donor_names import name_donors
from fec.matching.identity_rules import IdentityRules
from fec.matching.phases import match_donors
from fec.rules import Rules

logger = get_logger(__name__)
# What only a person has: a committee or an organisation leaves them empty.
_PERSON_COLUMNS = ["contributor_first_name", "contributor_last_name", "contributor_employer", "contributor_occupation"]


def identify_donors(
    df_clean: pd.DataFrame, identity_rules: IdentityRules, earlier_keys: dict | None = None
) -> pd.DataFrame:
    """Assign one donor_key to each identity; earlier_keys keeps keys stable."""
    df_clean = df_clean.reset_index(drop=True)
    # The hold rules change this status later.
    df_clean["identity_status"] = "confirmed"
    hold_group = held_groups(df_clean, identity_rules)
    # A held filing (a joint name, an unproven owner) belongs to no donor and cannot join two people.
    matched = df_clean["entity_type"].eq("INDIVIDUAL") & hold_group.eq("")
    match = match_donors(df_clean[matched], identity_rules)
    apply_donor_key(df_clean, match["donor_key"])
    df_clean = df_clean.join(match.drop(columns="donor_key"))
    if earlier_keys:
        lost = keep_earlier_keys(df_clean, earlier_keys, skip=hold_group.ne(""))
        if lost:
            logger.warning(
                "WARNING: %s earlier donor keys no longer used (split or merged): %s", len(lost), ", ".join(lost[:5])
            )
    # Saved by clean.py so the next run reuses these keys: it reads those of the matched filings, no others.
    df_clean["_matched_key"] = df_clean["donor_key"].where(matched)
    hold_unproven_filings(df_clean, hold_group, identity_rules.held_filings)
    validate_donors(df_clean, identity_rules)
    return df_clean


def standardize_donors(df_clean: pd.DataFrame, rules: Rules) -> pd.DataFrame:
    """Make each donor consistent across filings."""
    df = df_clean.reset_index(drop=True)
    # An unconfirmed filing stands alone during every donor-history repair.
    unconfirmed = df["identity_status"].ne("confirmed")
    matched_keys = df.loc[unconfirmed, "donor_key"].copy()
    df.loc[unconfirmed, "donor_key"] = matched_keys + "|" + df.loc[unconfirmed, "sub_id"].astype(str)

    name_donors(df, rules.identity.donor_names)
    apply_donor_company_rows(df, rules.work.company_names)
    # After matching, so an address spelling never changes who a donor is.
    align_donor_addresses(df)

    df.loc[df["entity_type"].ne("INDIVIDUAL"), _PERSON_COLUMNS] = np.nan
    df.loc[matched_keys.index, "donor_key"] = matched_keys
    return df
