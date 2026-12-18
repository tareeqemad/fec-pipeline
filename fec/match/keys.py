"""Identity rules, donor keys, held filings and donor checks."""

import hashlib
from dataclasses import dataclass
from itertools import combinations, product

import pandas as pd

from fec import common

logger = common.get_logger(__name__)

KEY_LENGTH = 12  # hex characters of a donor key
_PLACE_COLUMNS = ["contributor_name", "contributor_city", "contributor_state", "contributor_zip"]


@dataclass(frozen=True)
class IdentityRules:
    """The reviewed donor identity rules."""

    separations: frozenset[frozenset[tuple]]
    separation_anchors: tuple[tuple[str, str], ...]
    merges: tuple[tuple[str, str], ...]
    proposed_merges: tuple[dict, ...]
    donor_names: dict[str, str]
    held_filings: dict[str, str]
    held_addresses: dict[tuple[str, str, str], str]


def build_identity_rules(rows: list[dict]) -> IdentityRules:
    """Read the donor identity rows of identity_rules.csv."""
    merges = common.select_action_rows(rows, "merge_keys")
    named = [row["where"] for row in merges if row["canonical_name"]]
    if named:
        raise ValueError(f"{named[0]}: a merge_keys row names no canonical_name; a committee's name is a name_fix row")
    proposed = [row for row in merges if row["review_status"] == "proposed"]
    if proposed:
        logger.info("Skipped %s unreviewed merge proposals. See identity_proposals.csv.", len(proposed))
    separations, anchors = _collect_separations(common.select_action_rows(rows, "separate"))
    return IdentityRules(
        separations=separations,
        separation_anchors=anchors,
        merges=tuple((row["sub_id_a"], row["sub_id_b"]) for row in merges if row["review_status"] != "proposed"),
        proposed_merges=tuple(proposed),
        donor_names=_collect_donor_names(common.select_action_rows(rows, "donor_name")),
        held_filings={row["sub_id"]: row["group"] for row in common.select_action_rows(rows, "hold")},
        held_addresses={
            _get_held_address(row): row["group"] for row in common.select_action_rows(rows, "hold_address")
        },
    )


def _collect_separations(rows: list[dict]) -> tuple[frozenset, tuple]:
    """Collect separation rules and optional receipt pairs for reporting."""
    separations, anchors = set(), []
    for row in rows:
        a, b = row["sub_id_a"], row["sub_id_b"]
        if a or b:
            if not a or not b or a == b:
                raise ValueError(f"{row['where']}: expected two distinct separation anchors")
            anchors.append((a, b))
        fields = ["name"]
        if all(row[key] for key in ("city_a", "state_a", "city_b", "state_b")):
            fields.extend(("city", "state"))
            if row["zip_a"] and row["zip_b"]:
                fields.append("zip")
        places = (tuple(common.uppercase_text(row[f"{field}_{side}"]) for field in fields) for side in "ab")
        separations.add(frozenset(places))
    return frozenset(separations), tuple(anchors)


def _collect_donor_names(rows: list[dict]) -> dict[str, str]:
    """Return the reviewed name of each donor_name row's filing."""
    donor_names = {}
    for row in rows:
        name = common.uppercase_text(row["canonical_name"])
        if name.count(",") != 1 or not all(part.strip() for part in name.split(",")):
            raise ValueError(
                f"{row['where']}: the donor_name row of filing {row['anchor_sub_id']} names no LAST, FIRST"
            )
        donor_names[row["anchor_sub_id"]] = name
    return donor_names


def _get_held_address(row: dict) -> tuple[str, str, str]:
    """Return the name, street and ZIP5 a hold_address row names."""
    return tuple(map(common.uppercase_text, (row["name_a"], row["street_a"], row["zip_a"])))


def find_held_groups(df: pd.DataFrame, identity_rules: IdentityRules) -> pd.Series:
    """Return each filing's hold group, or empty."""
    groups = df["sub_id"].map(identity_rules.held_filings).fillna("")
    addresses = read_filed_places(df, street=True)
    by_address = addresses.map(lambda address: identity_rules.held_addresses.get(address, ""))
    return groups.where(groups != "", by_address)


def read_filed_places(filings: pd.DataFrame, *, street: bool = False) -> pd.Series:
    """Normalize name and place for separation or address holds."""
    columns = ["contributor_name", "contributor_street_1", "contributor_zip"] if street else _PLACE_COLUMNS
    places = filings[columns].map(common.uppercase_text)
    return pd.Series(list(places.itertuples(index=False, name=None)), index=filings.index, dtype=object)


def build_group_key(text: str) -> str:
    """Return the key of a group named by text."""
    return hashlib.sha256(text.encode()).hexdigest()[:KEY_LENGTH]


def build_hold_key(group: str) -> str:
    """Return the donor key of a hold group."""
    return build_group_key(f"HOLD|{group}")


def build_organization_keys(names: pd.Series) -> pd.Series:
    """Return each organization's key, built from its name."""
    return names.str.upper().str.replace(".", "").str.replace(" ", "").map(build_group_key)


def keep_earlier_keys(new_keys: pd.Series, sub_ids: pd.Series, earlier: dict) -> tuple[pd.Series, list[str]]:
    """Return each group's earlier key, and the unused keys."""
    old_keys = sub_ids.map(earlier)
    pairs = pd.DataFrame({"new": new_keys, "old": old_keys}).dropna()
    counts = pairs.groupby(["old", "new"]).size().reset_index(name="rows")
    counts = counts.sort_values(["rows", "old", "new"], ascending=[False, True, True])
    rename, taken = {}, set()
    for old, new in zip(counts["old"], counts["new"], strict=True):
        if new not in rename and old not in taken:
            rename[new] = old
            taken.add(old)
    collisions = (set(new_keys) & taken) - rename.keys()
    for new in collisions:
        rename[new] = build_group_key(f"split|{new}")
    return new_keys.map(lambda key: rename.get(key, key)), sorted(set(pairs["old"]) - taken)


def find_held_keys(identity_rules: IdentityRules) -> set[str]:
    """Return the donor keys of the held groups."""
    groups = set(identity_rules.held_filings.values()) | set(identity_rules.held_addresses.values())
    return {build_hold_key(group) for group in groups}


def validate_donors(df: pd.DataFrame, identity_rules: IdentityRules) -> None:
    """Stop on a donor with JR and SR, or separated."""
    columns = ["donor_key", "_generational_suffix", *_PLACE_COLUMNS]
    people = df.loc[df["entity_type"].eq("INDIVIDUAL"), columns].drop_duplicates()
    suffixes = people[people["_generational_suffix"] != ""].groupby("donor_key")["_generational_suffix"].nunique()
    conflicts = suffixes[suffixes > 1]
    if not conflicts.empty:
        raise ValueError(f"JR/SR identity guard rejected donor(s): {', '.join(conflicts.index[:3])}")
    multiple = people[people["donor_key"].duplicated(keep=False)]
    for donor_key, group in read_filed_places(multiple).groupby(multiple["donor_key"]):
        for pair in combinations(sorted(set(group)), 2):
            if are_places_kept_apart({pair[0]}, {pair[1]}, identity_rules):
                raise ValueError(f"Donor identity rules joined a separation pair under {donor_key}: {pair}")


def are_places_kept_apart(places_a: set, places_b: set, identity_rules: IdentityRules) -> bool:
    """Compare names, names with city/state, then full ZIP5 places."""
    return any(
        frozenset((a[:size], b[:size])) in identity_rules.separations
        for a, b in product(places_a, places_b)
        for size in (1, 3, 4)
    )


def are_filings_kept_apart(filings_a: pd.DataFrame, filings_b: pd.DataFrame, identity_rules: IdentityRules) -> bool:
    """Say whether a separate row keeps two sides apart."""
    for a, b in identity_rules.separation_anchors:
        if (a in filings_a.index and b in filings_b.index) or (b in filings_a.index and a in filings_b.index):
            return True
    return are_places_kept_apart(set(read_filed_places(filings_a)), set(read_filed_places(filings_b)), identity_rules)
