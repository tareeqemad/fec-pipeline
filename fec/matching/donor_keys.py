"""Name the donor groups matching found: a key per group, the earlier key when the group had one."""

import hashlib

import pandas as pd

from fec.common.log import get_logger
from fec.matching.identity_rules import IdentityRules, separated_places_in
from fec.matching.name_compare import normalize_committee_name

logger = get_logger(__name__)


def _short_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def individual_record_id(name: str, place: str, suffix: str) -> str:
    """Individual record ID for matching: the cleaned name, its place (ZIP5) and its generation suffix."""
    base = f"{name}|{place}"
    return f"{base}|{suffix}" if suffix else base


def non_individual_donor_key(name: object) -> str:
    """Build the shared key used by organizations and committees."""
    return _short_hash(normalize_committee_name(name))


def keys_for_groups(components: dict) -> dict:
    """Assign a group root's key to every member."""
    profile_keys = {}
    for root, members in components.items():
        profile_keys.update(dict.fromkeys(members, _short_hash(root)))
    return profile_keys


def apply_donor_key(df: pd.DataFrame, matched_keys: pd.Series) -> None:
    """Write the key of each matched filing; a committee or an organisation hashes its normalized name."""
    # A held individual was not matched: hold_unproven_filings gives that filing its key.
    df["donor_key"] = matched_keys
    others = df["entity_type"].ne("INDIVIDUAL")
    df.loc[others, "donor_key"] = df.loc[others, "contributor_name"].map(non_individual_donor_key)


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
            rename[new] = _short_hash(f"split|{new}")
    df.loc[people, "donor_key"] = new_keys.map(lambda key: rename.get(key, key))
    return sorted(set(pairs["old"]) - taken)


def hold_unproven_filings(df: pd.DataFrame, groups: pd.Series, held_filings: dict[str, str]) -> None:
    """Unresolved filing groups (held_groups) get separate keys, away from totals."""
    held = groups != ""
    missing = len(set(held_filings) - set(df.loc[held, "sub_id"].astype(str)))
    if missing:
        logger.warning("  %s held filings not in the data", missing)
    df.loc[held, "donor_key"] = ("HOLD|" + groups[held]).map(_short_hash)
    df.loc[held, "identity_status"] = "held"


def validate_separations(df: pd.DataFrame, rules: IdentityRules) -> None:
    """Reject a donor containing a verified separation pair."""
    people = df[df["entity_type"].eq("INDIVIDUAL")]
    for donor_key, filings in people.groupby("donor_key"):
        pair = separated_places_in(filings, rules)
        if pair:
            raise ValueError(f"Donor identity rules joined a separation pair under {donor_key}: {pair}")
