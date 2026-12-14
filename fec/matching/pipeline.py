"""Give every person one donor key and make each donor's filings consistent.

Steps, in order:
    identify_donors
        1. held_groups                  the filings a reviewed rule holds, read once: they are not matched
        2. match_donors                 score name pairs and join the same person on proof: a shared street,
                                        ZIP5 or employer (matcher.py, phases.py); a pair with none is written
                                        in _unproven_with, and each filing's profile in _profile_id, for
                                        data/reports/identity_proposals.csv (proposals.py)
        3. apply_donor_key              write the key on every matched filing, committee and organisation
        4. keep_earlier_keys            reuse last month's keys (data/cache/donor_keys.csv)
        5. apply_curated_key_merges     reviewed merges (data/rules/donor_identity_rules.csv)
        6. hold_unproven_filings        filings whose owner is not proven count toward nobody
        7. validate_separations         stop if a reviewed separation was joined
    standardize_donors
        1. _separate_network_filings    network names filed as people
        2. canonicalize_donor_names     one surname and given name per donor
           apply_reviewed_donor_names   the reviewed name of a donor who files two forms of it
        3. canonicalize_current_employers, align_houses (one spelling of one house), unify_units,
           apply_name_corrections
        4. the donor work steps in the order donor_work.py lists them
        5. apply_filing_corrections, once: no later step writes over a reviewed cell; the occupations are
           categorized again, then categorize_from_donor
        6. canonicalize_committee_names
"""

import re

import numpy as np
import pandas as pd

from fec.cleaning.addresses.donor_addresses import align_houses, unify_units
from fec.cleaning.contributor_names import apply_name_corrections
from fec.cleaning.entity_types import apply_entity_overrides
from fec.cleaning.filing_corrections import apply_filing_corrections
from fec.cleaning.work.company_names import canonicalize_current_employers
from fec.common.log import get_logger
from fec.matching.donor_keys import (
    apply_curated_key_merges,
    apply_donor_key,
    hold_unproven_filings,
    keep_earlier_keys,
    non_individual_donor_key,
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
    fill_status_employer,
    recategorize_occupations,
    settle_retired_employer,
)
from fec.matching.identity_rules import held_groups
from fec.matching.matcher import match_donors

logger = get_logger(__name__)
# The region before or after POLITICAL NETWORK.
_NETWORK_NAME_RE = re.compile(r"^(?:POLITICAL NETWORK,\s*(.+)|(.+?)\s+POLITICAL NETWORK)$", re.IGNORECASE)
# What only a person has: a committee or an organisation leaves them empty.
_PERSON_COLUMNS = ["contributor_first_name", "contributor_last_name", "contributor_employer", "contributor_occupation"]


def identify_donors(df_clean: pd.DataFrame, earlier_keys: dict | None = None) -> pd.DataFrame:
    """Assign one donor_key to each identity; earlier_keys keeps keys stable."""
    df_clean = df_clean.reset_index(drop=True)
    # Hold rules and network classification can change this status later.
    df_clean["identity_status"] = "confirmed"
    hold_group = held_groups(df_clean)
    # A held filing (a joint name, an unproven owner) belongs to no donor and cannot join two people.
    matched = df_clean["entity_type"].eq("INDIVIDUAL") & hold_group.eq("")
    matched_keys, profile_ids, unproven = match_donors(df_clean[matched])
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
    apply_curated_key_merges(df_clean)
    hold_unproven_filings(df_clean, hold_group)
    _validate_generational_suffixes(df_clean)
    validate_separations(df_clean)
    return df_clean


def _note_unproven_pairs(df: pd.DataFrame, unproven: list[tuple]) -> None:
    """Write on the first filing of a profile the sub_ids of the profiles it may be but was not joined to."""
    others = {}
    for label_a, label_b in unproven:
        others.setdefault(label_a, []).append(str(df.at[label_b, "sub_id"]))
    df["_unproven_with"] = ""
    for label, sub_ids in others.items():
        df.at[label, "_unproven_with"] = " ".join(sub_ids)


def standardize_donors(df_clean: pd.DataFrame) -> pd.DataFrame:
    """Make each donor consistent across filings."""
    df = df_clean.reset_index(drop=True)
    _separate_network_filings(df)
    # An unconfirmed filing stands alone during every donor-history repair.
    unconfirmed = df["identity_status"].ne("confirmed")
    matched_keys = df.loc[unconfirmed, "donor_key"].copy()
    df.loc[unconfirmed, "donor_key"] = matched_keys + "|" + df.loc[unconfirmed, "sub_id"].astype(str)

    canonicalize_donor_names(df)
    apply_reviewed_donor_names(df)
    canonicalize_current_employers(df)
    # After matching, so a street spelling never changes who a donor is; before the units, which key on the street.
    align_houses(df)
    unify_units(df, donor="donor_key")
    apply_name_corrections(df)
    fill_occupation_from_donor(df)
    fill_status_employer(df)
    apply_entity_overrides(df)
    settle_retired_employer(df)
    # The reviewed cells, once and after every automatic step: a correction never changes who the donor is.
    apply_filing_corrections(df)
    recategorize_occupations(df)
    # Last, on the employers and occupations as they will be saved: the quality gate checks it the same way.
    categorize_from_donor(df)
    canonicalize_committee_names(df)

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


def _separate_network_filings(df: pd.DataFrame) -> None:
    names = df["contributor_name"].fillna("").astype(str)
    # Only the few names that say POLITICAL NETWORK are read by the pattern.
    candidates = names[df["entity_type"].eq("INDIVIDUAL") & names.str.upper().str.contains("POLITICAL NETWORK")]
    parts = candidates.str.extract(_NETWORK_NAME_RE)
    region = parts[0].fillna(parts[1])
    rows = region.index[region.notna()]
    network_names = region[rows].str.strip().str.upper() + " POLITICAL NETWORK"
    df.loc[rows, "contributor_name"] = network_names
    df.loc[rows, ["entity_type", "occupation_category"]] = "ORGANIZATION"
    df.loc[rows, "identity_status"] = "unresolved"
    df.loc[rows, [*_PERSON_COLUMNS, "previous_employer"]] = np.nan
    filing_names = network_names + " " + df.loc[rows, "sub_id"].astype(str)
    df.loc[rows, "donor_key"] = filing_names.map(non_individual_donor_key)
