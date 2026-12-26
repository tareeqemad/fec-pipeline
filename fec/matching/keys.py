"""Identity rules, donor keys, held filings and donor checks."""

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import combinations, product

import pandas as pd

from fec.shared import rules, text_tools

# Hex characters of a donor key.
_KEY_LENGTH = 12
_HOLD_ACTIONS = ("hold", "hold_address")
_PLACE_COLUMNS = ("contributor_name", "contributor_city", "contributor_state", "contributor_zip")
_HELD_ADDRESS_COLUMNS = ("contributor_name", "contributor_street_1", "contributor_zip")


# The reviewed donor identity rules.
@dataclass(frozen=True)
class IdentityRules:
    separations: frozenset[frozenset[tuple[str, ...]]]
    merges: tuple[tuple[str, str], ...]
    proposed_merges: tuple[dict, ...]
    donor_names: dict[str, str]
    standalone: dict[str, str]
    held_filings: dict[str, str]
    held_addresses: dict[tuple[str, str, str], str]


# Read the donor identity rows of identity_rules.csv.
def build_identity_rules(rows: list[dict]) -> IdentityRules:
    merges = rules.select_action_rows(rows, "merge_keys")
    named = [row["where"] for row in merges if row["canonical_name"]]
    if named:
        raise ValueError(f"{named[0]}: a merge_keys row names no canonical_name; a committee's name is a name_fix row")
    proposed = [row for row in merges if row["review_status"] == "proposed"]
    separations = _collect_separations(rules.select_action_rows(rows, "separate"))
    address_fields = ("name_a", "street_a", "zip_a")
    return IdentityRules(
        separations=separations,
        merges=tuple((row["sub_id_a"], row["sub_id_b"]) for row in merges if row["review_status"] != "proposed"),
        proposed_merges=tuple(proposed),
        donor_names=_collect_donor_names(rules.select_action_rows(rows, "donor_name")),
        standalone={
            row["sub_id"]: build_group_key("SOLO|" + row["group"])
            for row in rules.select_action_rows(rows, "standalone")
        },
        held_filings={row["sub_id"]: row["group"] for row in rules.select_action_rows(rows, "hold")},
        held_addresses={
            tuple(text_tools.uppercase_text(row[field]) for field in address_fields): row["group"]
            for row in rules.select_action_rows(rows, "hold_address")
        },
    )


# Return the names and places separate rows keep apart.
def _collect_separations(rows: list[dict]) -> frozenset[frozenset[tuple[str, ...]]]:
    separations = set()
    for row in rows:
        fields = ["name"]
        if all(row[key] for key in ("city_a", "state_a", "city_b", "state_b")):
            fields.extend(("city", "state"))
            if row["zip_a"] and row["zip_b"]:
                fields.append("zip")
        places = (tuple(text_tools.uppercase_text(row[f"{field}_{side}"]) for field in fields) for side in "ab")
        separations.add(frozenset(places))
    return frozenset(separations)


# Return the reviewed name of each donor_name row's filing.
def _collect_donor_names(rows: list[dict]) -> dict[str, str]:
    donor_names = {}
    for row in rows:
        name = text_tools.uppercase_text(row["canonical_name"])
        if name.count(",") != 1 or not all(part.strip() for part in name.split(",")):
            raise ValueError(
                f"{row['where']}: the donor_name row of filing {row['anchor_sub_id']} names no LAST, FIRST"
            )
        donor_names[row["anchor_sub_id"]] = name
    return donor_names


# Return each filing's hold group, or empty.
def find_held_groups(df: pd.DataFrame, identity_rules: IdentityRules) -> pd.Series:
    groups = df["sub_id"].map(identity_rules.held_filings).fillna("")
    addresses = build_name_places(df, _HELD_ADDRESS_COLUMNS)
    by_address = addresses.map(lambda address: identity_rules.held_addresses.get(address, ""))
    return groups.where(groups.ne(""), by_address)


# Normalize name and place for separation or address holds.
def build_name_places(filings: pd.DataFrame, columns: tuple[str, ...] = _PLACE_COLUMNS) -> pd.Series:
    places = filings[list(columns)].map(text_tools.uppercase_text)
    return pd.Series(list(places.itertuples(index=False, name=None)), index=filings.index, dtype=object)


# Return the key of a group named by text.
def build_group_key(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:_KEY_LENGTH]


# Return the donor key of a hold group.
def build_hold_key(group: str) -> str:
    return build_group_key(f"HOLD|{group}")


# Return each organization's key, built from its name.
def build_organization_keys(names: pd.Series) -> pd.Series:
    return names.str.upper().str.replace(".", "").str.replace(" ", "").map(build_group_key)


# Key verified committees by ID and isolate unresolved receipts.
def build_committee_keys(filings: pd.DataFrame) -> pd.Series:
    ids = filings["contributor_committee_id"]
    return ids.where(ids.ne(""), "held-" + filings["sub_id"])


# Return each group's earlier key, and the unused keys.
def keep_earlier_keys(new_keys: pd.Series, sub_ids: pd.Series, earlier: dict[str, str]) -> tuple[pd.Series, list[str]]:
    old_keys = sub_ids.map(earlier)
    pairs = pd.DataFrame({"new": new_keys, "old": old_keys}).dropna()
    counts = pairs.groupby(["old", "new"]).size().reset_index(name="rows")
    counts = counts.sort_values(["rows", "old", "new"], ascending=[False, True, True])
    rename, taken = {}, set()
    for pair in counts.itertuples(index=False):
        if pair.new not in rename and pair.old not in taken:
            rename[pair.new] = pair.old
            taken.add(pair.old)
    collisions = (set(new_keys) & taken) - rename.keys()
    rename.update({new: build_group_key(f"split|{new}") for new in collisions})
    return new_keys.map(lambda key: rename.get(key, key)), sorted(set(pairs["old"]) - taken)


# Return the donor keys the hold rows give.
def find_held_keys(rows: list[dict]) -> set[str]:
    return {build_hold_key(row["group"]) for row in rows if row["action"] in _HOLD_ACTIONS}


# Mark the filings under a held donor key.
def find_held_filings(df: pd.DataFrame, held_keys: set[str]) -> pd.Series:
    return df["donor_key"].isin(held_keys) | df["donor_key"].str.startswith("held-")


# Stop on a donor with JR and SR, or separated.
def check_donors(df: pd.DataFrame, identity_rules: IdentityRules) -> None:
    columns = ["donor_key", "_generational_suffix", *_PLACE_COLUMNS]
    people = df.loc[df["entity_type"].eq("INDIVIDUAL"), columns].drop_duplicates()
    suffixes = people[people["_generational_suffix"].ne("")].groupby("donor_key")["_generational_suffix"].nunique()
    conflicts = suffixes[suffixes > 1]
    if not conflicts.empty:
        raise ValueError(f"JR/SR identity guard rejected donor(s): {', '.join(conflicts.index[:3])}")
    multiple = people[people["donor_key"].duplicated(keep=False)]
    for donor_key, group in build_name_places(multiple).groupby(multiple["donor_key"]):
        for pair in combinations(sorted(set(group)), 2):
            if are_places_kept_apart({pair[0]}, {pair[1]}, identity_rules):
                raise ValueError(f"Donor identity rules joined a separation pair under {donor_key}: {pair}")


# Compare names, names with city/state, then full ZIP5 places.
def are_places_kept_apart(
    places_a: Iterable[tuple[str, ...]], places_b: Iterable[tuple[str, ...]], identity_rules: IdentityRules
) -> bool:
    return any(
        frozenset((a[:size], b[:size])) in identity_rules.separations
        for a, b in product(places_a, places_b)
        for size in (1, 3, 4)
    )
