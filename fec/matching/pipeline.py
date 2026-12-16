"""Give every person one donor key and make each donor's filings consistent.

Steps, in the order the code runs them:
    identify_donors
        1. held_groups                  the filings a reviewed rule holds, read once: they are not matched
        2. match_donors                 one name in one ZIP5 is a profile; find candidate name pairs, then join
                                        them on proof, strongest first: a shared street, ZIP5, employer, unless
                                        a middle name, a JR/SR or a separate row stops it (matcher.py,
                                        phases.py); then the reviewed merges join the donors of their two
                                        filings (data/rules/identity_rules.csv)
        3. apply_donor_key              write the key on every matched filing, committee and organisation;
                                        the pairs left apart go in _unproven_with and the pairs joined on an
                                        employer alone in _employer_join_with, for
                                        data/reports/identity_proposals.csv (proposals.py)
        4. keep_earlier_keys            reuse last month's keys (data/cache/donor_keys.csv): it names groups only
        5. hold_unproven_filings        filings whose owner is not proven count toward nobody
        6. _validate_generational_suffixes, validate_separations
                                        stop if a JR and a SR, or a reviewed separation, were joined
    standardize_donors
        1. canonicalize_donor_names     one surname and given name per donor
           apply_reviewed_donor_names   the reviewed name of a donor who files two forms of it, by a filing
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
    hold_unproven_filings,
    keep_earlier_keys,
    validate_separations,
)
from fec.matching.donor_names import apply_reviewed_donor_names, canonicalize_donor_names
from fec.matching.identity_rules import IdentityRules, held_groups
from fec.matching.matcher import match_donors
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
    apply_donor_key(df_clean, match.donor_keys)
    df_clean["_profile_id"] = match.profile_ids
    _note_pairs(df_clean, match.to_read, "_unproven_with")
    _note_pairs(df_clean, match.employer_joins, "_employer_join_with")
    if earlier_keys:
        lost = keep_earlier_keys(df_clean, earlier_keys, skip=hold_group.ne(""))
        if lost:
            logger.warning(
                "WARNING: %s earlier donor keys no longer used (split or merged): %s", len(lost), ", ".join(lost[:5])
            )
    # Saved by clean.py so the next run reuses these keys: it reads those of the matched filings, no others.
    df_clean["_matched_key"] = df_clean["donor_key"].where(matched)
    hold_unproven_filings(df_clean, hold_group, identity_rules.held_filings)
    _validate_generational_suffixes(df_clean)
    validate_separations(df_clean, identity_rules)
    return df_clean


def _note_pairs(df: pd.DataFrame, pairs: list[tuple], column: str) -> None:
    """Write in column, on the first filing of a profile, the sub_ids of the first filings of its paired profiles."""
    others = {}
    for label_a, label_b in pairs:
        others.setdefault(label_a, []).append(str(df.at[label_b, "sub_id"]))
    df[column] = ""
    for label, sub_ids in others.items():
        df.at[label, column] = " ".join(sub_ids)


def standardize_donors(df_clean: pd.DataFrame, rules: Rules) -> pd.DataFrame:
    """Make each donor consistent across filings."""
    df = df_clean.reset_index(drop=True)
    # An unconfirmed filing stands alone during every donor-history repair.
    unconfirmed = df["identity_status"].ne("confirmed")
    matched_keys = df.loc[unconfirmed, "donor_key"].copy()
    df.loc[unconfirmed, "donor_key"] = matched_keys + "|" + df.loc[unconfirmed, "sub_id"].astype(str)

    canonicalize_donor_names(df)
    apply_reviewed_donor_names(df, rules.identity.donor_names)
    apply_donor_company_rows(df, rules.work.company_names)
    # After matching, so an address spelling never changes who a donor is.
    align_donor_addresses(df)

    df.loc[df["entity_type"].ne("INDIVIDUAL"), _PERSON_COLUMNS] = np.nan
    df.loc[matched_keys.index, "donor_key"] = matched_keys
    return df


def _validate_generational_suffixes(df: pd.DataFrame) -> None:
    people = df[df["entity_type"] == "INDIVIDUAL"]
    suffixes = people[people["_generational_suffix"] != ""]
    conflicts = suffixes.groupby("donor_key")["_generational_suffix"].nunique()
    conflicts = conflicts[conflicts > 1]
    if not conflicts.empty:
        keys = ", ".join(conflicts.index.astype(str)[:3])
        raise ValueError(f"JR/SR identity guard rejected donor(s): {keys}")
