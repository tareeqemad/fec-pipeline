"""Name the donors matching found: a key per group, the earlier key when the group had one, a key per held group.

A held filing (a joint name, an unproven owner) belongs to no donor: it takes no part in matching and counts toward
nobody. The checks after the keys stop the run when one donor holds a JR and a SR, or a reviewed separate pair.
"""

import hashlib

import pandas as pd

from fec.common.log import get_logger
from fec.common.text import upper_single_spaced
from fec.matching.identity_rules import IdentityRules, separated_places_in

logger = get_logger(__name__)


def group_key(text: str) -> str:
    """Return the key of a group named by text: its root profile, a committee's name, a held group."""
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def held_groups(df: pd.DataFrame, rules: IdentityRules) -> pd.Series:
    """Return a hold rule's group per row: by sub_id, else by name, street and ZIP; '' for a filing not held."""
    groups = df["sub_id"].astype(str).str.strip().map(rules.held_filings).fillna("")
    places = zip(
        df["contributor_name"].map(upper_single_spaced),
        df["contributor_street_1"].map(upper_single_spaced),
        df["contributor_zip"].map(upper_single_spaced).str[:5],
        strict=True,
    )
    by_place = pd.Series([rules.held_addresses.get(place, "") for place in places], index=df.index)
    return groups.where(groups != "", by_place)


def apply_donor_key(df: pd.DataFrame, matched_keys: pd.Series) -> None:
    """Write the key of each matched filing; a committee or an organisation hashes its name without dots and spaces."""
    df["donor_key"] = matched_keys
    others = df["entity_type"].ne("INDIVIDUAL")
    names = df.loc[others, "contributor_name"].map(
        lambda name: str(name or "").upper().replace(".", "").replace(" ", "").strip()
    )
    df.loc[others, "donor_key"] = names.map(group_key)


def keep_earlier_keys(df: pd.DataFrame, earlier: dict, skip: pd.Series) -> list[str]:
    """Give each group the earlier key its filings had (skip: held filings claim none); return earlier keys unused.

    It only names the groups: who is one donor was decided in matching, reviewed merges included.
    """
    people = df["entity_type"].eq("INDIVIDUAL") & ~skip
    new_keys = df.loc[people, "donor_key"]
    old_keys = df.loc[people, "sub_id"].astype(str).map(earlier)
    pairs = pd.DataFrame({"new": new_keys, "old": old_keys}).dropna()
    counts = pairs.groupby(["old", "new"]).size().reset_index(name="rows")
    counts = counts.sort_values(["rows", "old", "new"], ascending=[False, True, True])
    rename, taken = {}, set()
    for old, new in zip(counts["old"], counts["new"], strict=True):
        if new not in rename and old not in taken:
            rename[new] = old
            taken.add(old)
    # A new key must not land on an earlier key now held by someone else.
    for new in set(new_keys) - set(rename):
        if new in taken:
            rename[new] = group_key(f"split|{new}")
    df.loc[people, "donor_key"] = new_keys.map(lambda key: rename.get(key, key))
    return sorted(set(pairs["old"]) - taken)


def hold_unproven_filings(df: pd.DataFrame, groups: pd.Series, held_filings: dict[str, str]) -> None:
    """Give each group of held filings (held_groups) a key of its own and the status held, away from totals."""
    held = groups != ""
    missing = len(set(held_filings) - set(df.loc[held, "sub_id"].astype(str)))
    if missing:
        logger.warning("  %s held filings not in the data", missing)
    df.loc[held, "donor_key"] = ("HOLD|" + groups[held]).map(group_key)
    df.loc[held, "identity_status"] = "held"


def validate_donors(df: pd.DataFrame, rules: IdentityRules) -> None:
    """Stop when one donor holds two generation suffixes (JR and SR) or a pair a separate row keeps apart."""
    people = df[df["entity_type"].eq("INDIVIDUAL")]
    suffixes = people[people["_generational_suffix"] != ""].groupby("donor_key")["_generational_suffix"].nunique()
    conflicts = suffixes[suffixes > 1]
    if not conflicts.empty:
        raise ValueError(f"JR/SR identity guard rejected donor(s): {', '.join(conflicts.index.astype(str)[:3])}")
    for donor_key, filings in people.groupby("donor_key"):
        pair = separated_places_in(filings, rules)
        if pair:
            raise ValueError(f"Donor identity rules joined a separation pair under {donor_key}: {pair}")
