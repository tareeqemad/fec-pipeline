"""Give every person one donor key; fec/cleaning/pipeline.py then aligns each donor's filings.

Steps of identify_donors, in order:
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
"""

import pandas as pd

from fec.common.log import get_logger
from fec.matching.donor_keys import (
    apply_donor_key,
    held_groups,
    hold_unproven_filings,
    keep_earlier_keys,
    validate_donors,
)
from fec.matching.identity_rules import IdentityRules
from fec.matching.phases import match_donors

logger = get_logger(__name__)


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
