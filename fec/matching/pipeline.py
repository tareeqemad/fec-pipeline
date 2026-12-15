"""Give every person one donor key and make each donor's filings consistent.

Steps, in the order the code runs them:
    identify_donors
        1. held_groups                  the filings a reviewed rule holds, read once: they are not matched
        2. match_donors                 score name pairs and join the same person on proof: a shared street,
                                        ZIP5 or employer (matcher.py, phases.py)
        3. apply_donor_key              write the key on every matched filing, committee and organisation;
                                        each filing's profile goes in _profile_id and a pair with no proof in
                                        _unproven_with, for data/reports/identity_proposals.csv (proposals.py)
        4. keep_earlier_keys            reuse last month's keys (data/cache/donor_keys.csv)
        5. apply_curated_key_merges     reviewed merges (data/rules/donor_identity_rules.csv)
        6. hold_unproven_filings        filings whose owner is not proven count toward nobody
        7. _validate_generational_suffixes, validate_separations
                                        stop if a JR and a SR, or a reviewed separation, were joined
    standardize_donors
        1. canonicalize_donor_names     one surname and given name per donor
           apply_reviewed_donor_names   the reviewed name of a donor who files two forms of it
        2. canonicalize_current_employers   the reviewed company names, a rule of the donor first
        3. align_houses, fill_number_only_streets, unify_units   one spelling of one house and its units
        4. fill_occupation_from_donor, settle_retired_employer   (donor_work.py)
        5. apply_filing_corrections, once: no later step writes over a reviewed cell; then
           recategorize_occupations and categorize_from_donor
        6. canonicalize_committee_names
        7. the person columns of a committee or an organisation are emptied
"""

import numpy as np
import pandas as pd

from fec.cleaning.addresses.donor_addresses import align_houses, fill_number_only_streets, unify_units
from fec.cleaning.filing_corrections import apply_filing_corrections
from fec.cleaning.work.company_names import canonicalize_current_employers
from fec.common.log import get_logger
from fec.matching.donor_keys import (
    apply_curated_key_merges,
    apply_donor_key,
    hold_unproven_filings,
    keep_earlier_keys,
    validate_separations,
)
from fec.matching.donor_names import (
    apply_reviewed_donor_names,
    canonicalize_committee_names,
    canonicalize_donor_names,
)
from fec.matching.donor_work import (
    categorize_from_donor,
    fill_occupation_from_donor,
    recategorize_occupations,
    settle_retired_employer,
)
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
    matched_keys, profile_ids, unproven = match_donors(df_clean[matched], identity_rules)
    apply_donor_key(df_clean, matched_keys)
    df_clean["_profile_id"] = profile_ids
    _note_unproven_pairs(df_clean, unproven)
    if earlier_keys:
        lost = keep_earlier_keys(df_clean, earlier_keys, skip=hold_group.ne(""))
        if lost:
            logger.warning(
                "WARNING: %s earlier donor keys no longer used (split or merged): %s", len(lost), ", ".join(lost[:5])
            )
    # Saved by clean.py so the next run reuses these keys: it reads those of the matched filings, no others.
    df_clean["_matched_key"] = df_clean["donor_key"].where(matched)
    apply_curated_key_merges(df_clean, identity_rules.key_merges)
    hold_unproven_filings(df_clean, hold_group, identity_rules.held_filings)
    _validate_generational_suffixes(df_clean)
    validate_separations(df_clean, identity_rules)
    return df_clean


def _note_unproven_pairs(df: pd.DataFrame, unproven: list[tuple]) -> None:
    """Write on the first filing of a profile the sub_ids of the profiles it may be but was not joined to."""
    others = {}
    for label_a, label_b in unproven:
        others.setdefault(label_a, []).append(str(df.at[label_b, "sub_id"]))
    df["_unproven_with"] = ""
    for label, sub_ids in others.items():
        df.at[label, "_unproven_with"] = " ".join(sub_ids)


def standardize_donors(df_clean: pd.DataFrame, rules: Rules) -> pd.DataFrame:
    """Make each donor consistent across filings."""
    df = df_clean.reset_index(drop=True)
    # An unconfirmed filing stands alone during every donor-history repair.
    unconfirmed = df["identity_status"].ne("confirmed")
    matched_keys = df.loc[unconfirmed, "donor_key"].copy()
    df.loc[unconfirmed, "donor_key"] = matched_keys + "|" + df.loc[unconfirmed, "sub_id"].astype(str)

    canonicalize_donor_names(df)
    apply_reviewed_donor_names(df, rules.identity.donor_names)
    canonicalize_current_employers(df, rules.work.company_names)
    # After matching, so a street spelling never changes who a donor is; before the units, which key on the street.
    align_houses(df)
    # A house number filed alone takes the donor's one street at that number, before the units key on the street.
    fill_number_only_streets(df)
    unify_units(df, donor="donor_key")
    fill_occupation_from_donor(df)
    settle_retired_employer(df)
    # The reviewed cells, once and after every automatic step: a correction never changes who the donor is.
    apply_filing_corrections(df, rules.filing_corrections)
    recategorize_occupations(df, rules.filing_corrections, rules.work.categories)
    # Last, on the employers and occupations as they will be saved: the quality gate checks it the same way.
    categorize_from_donor(df)
    canonicalize_committee_names(df, rules.identity.committee_names)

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
