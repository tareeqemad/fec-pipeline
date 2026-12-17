"""Identity rules, donor keys, held filings and donor checks."""

import hashlib
import re
from dataclasses import dataclass
from itertools import combinations

import pandas as pd

from fec import common, paths

logger = common.get_logger(__name__)

KEY_LENGTH = 12  # hex characters of a donor key


@dataclass(frozen=True)
class IdentityRules:
    """The reviewed donor identity rules."""

    separate_names: frozenset[frozenset[str]]
    separate_places: frozenset[frozenset[tuple]]
    confirmed_suffixes: dict[str, tuple[str, str]]
    separate_filings: tuple[tuple[str, str], ...]
    confirmed_aliases: tuple[tuple[str, str, str, str], ...]
    reviewed_contacts: tuple[tuple[str, str], ...]
    recipient_aliases: tuple[tuple[str, str, str, str], ...]
    merges: tuple[tuple[str, str], ...]
    proposed_merges: tuple[dict, ...]
    donor_names: dict[str, str]
    joint_groups: frozenset[str]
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
        logger.info("%s merge_keys proposals pending review: not applied (identity_proposals.csv)", len(proposed))
    separate_names, separate_places = _collect_separations(common.select_action_rows(rows, "separate"))
    joint_groups = frozenset(row["group"] for row in rows if row["action"] in {"joint_hold", "joint_hold_address"})
    if any(row["group"] in joint_groups for row in rows if row["action"] in {"hold", "hold_address"}):
        raise ValueError("A review group cannot mix joint and ordinary holds")
    return IdentityRules(
        joint_groups=joint_groups,
        separate_names=separate_names,
        separate_places=separate_places,
        confirmed_suffixes={
            row["sub_id"]: (row["name_a"], row["group"]) for row in common.select_action_rows(rows, "confirm_suffix")
        },
        separate_filings=tuple(
            (row["sub_id_a"], row["sub_id_b"]) for row in common.select_action_rows(rows, "separate_filings")
        ),
        confirmed_aliases=tuple(
            (row["sub_id_a"], row["sub_id_b"], row["name_a"], row["name_b"])
            for row in common.select_action_rows(rows, "confirm_alias")
        ),
        reviewed_contacts=tuple(
            (row["sub_id_a"], row["sub_id_b"]) for row in common.select_action_rows(rows, "review_contact")
        ),
        recipient_aliases=tuple(
            (row["sub_id_a"], row["sub_id_b"], row["name_a"], row["name_b"])
            for row in common.select_action_rows(rows, "recipient_alias")
        ),
        merges=tuple((row["sub_id_a"], row["sub_id_b"]) for row in merges if row["review_status"] != "proposed"),
        proposed_merges=tuple(proposed),
        donor_names=_collect_donor_names(common.select_action_rows(rows, "donor_name")),
        held_filings={row["sub_id"]: row["group"] for row in rows if row["action"] in {"hold", "joint_hold"}},
        held_addresses={
            _get_held_address(row): row["group"]
            for row in rows
            if row["action"] in {"hold_address", "joint_hold_address"}
        },
    )


def _collect_separations(rows: list[dict]) -> tuple[frozenset, frozenset]:
    """Return the names, and the places, separate rows keep apart."""
    separate_names, separate_places = set(), set()
    for row in rows:
        side_a, side_b = separation_sides(row)
        if side_a[1]:
            separate_places.add(frozenset((side_a, side_b)))
        else:
            separate_names.add(frozenset((side_a[0], side_b[0])))
    return frozenset(separate_names), frozenset(separate_places)


def separation_sides(row: dict) -> tuple[tuple, tuple]:
    """Use only geography specified for both separation anchors."""
    left, right = (_separate_place(row, side) for side in ("a", "b"))
    if not all(left[1:3] + right[1:3]):
        return (left[0], "", "", ""), (right[0], "", "", "")
    if not (left[3] and right[3]):
        return (*left[:3], ""), (*right[:3], "")
    return left, right


def _separate_place(row: dict, side: str) -> tuple[str, str, str, str]:
    """Return one side's name and place of a separate row."""
    parts = (row[f"name_{side}"], row[f"city_{side}"], row[f"state_{side}"], row[f"zip_{side}"])
    return tuple(map(common.uppercase_text, parts))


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
    return (
        common.uppercase_text(row["name_a"]),
        common.uppercase_text(row["street_a"]),
        common.uppercase_text(row["zip_a"]),
    )


_JOINT_NAMES = re.compile(r"[A-Z]\s*(?:[/&+]|\bAND\b)\s*[A-Z]", re.IGNORECASE)


def has_joint_names(df: pd.DataFrame) -> pd.Series:
    """Detect explicit joint separators in either name field."""
    return df["contributor_first_name"].fillna("").astype(str).str.contains(_JOINT_NAMES) | df[
        "contributor_name"
    ].fillna("").astype(str).str.contains(_JOINT_NAMES)


def find_held_groups(df: pd.DataFrame, identity_rules: IdentityRules) -> pd.Series:
    """Return each filing's hold group, or empty."""
    groups = df["sub_id"].map(identity_rules.held_filings).fillna("")
    places = zip(
        df["contributor_name"].map(common.uppercase_text),
        df["contributor_street_1"].map(common.uppercase_text),
        df["contributor_zip"].map(common.uppercase_text),
        strict=True,
    )
    by_place = pd.Series([identity_rules.held_addresses.get(place, "") for place in places], index=df.index)
    joint = groups.isin(identity_rules.joint_groups) | by_place.isin(identity_rules.joint_groups)
    joint |= has_joint_names(df) | df.get("_filed_joint", False)
    joint &= df["entity_type"].eq("INDIVIDUAL")
    return groups.where(groups != "", by_place).mask(joint, "JOINT|" + df["sub_id"].astype(str))


def read_filed_places(filings: pd.DataFrame) -> pd.Series:
    """Return each filing's name, city, state and ZIP5."""
    columns = ["contributor_name", "contributor_city", "contributor_state", "contributor_zip"]
    places = filings[columns].map(common.uppercase_text)
    return pd.Series(list(places.itertuples(index=False, name=None)), index=filings.index, dtype=object)


def build_group_key(text: str) -> str:
    """Return the key of a group named by text."""
    return hashlib.sha256(text.encode()).hexdigest()[:KEY_LENGTH]


def build_hold_key(group: str) -> str:
    """Return the donor key of a hold group."""
    return build_group_key(f"HOLD|{group}")


def build_organization_keys(filings: pd.DataFrame) -> pd.Series:
    """Identify candidate committees independently of their display names."""
    names = filings["contributor_name"].str.upper().str.replace(".", "").str.replace(" ", "")
    result = names.map(build_group_key)
    if filings.empty:
        return result
    ids = common.strip_text(filings["fec_contributor_id"])
    candidates = filings["fec_entity_type"].eq("CCM") & ids.str.fullmatch(r"C[0-9]{8}")
    legacy = common.read_text_csv(paths.COMMITTEE_KEYS)
    if (
        not legacy["fec_id"].str.fullmatch(r"C[0-9]{8}").all()
        or not legacy["donor_key"].str.fullmatch(rf"[0-9a-f]{{{KEY_LENGTH}}}").all()
    ):
        raise ValueError("Invalid committee ID or donor key")
    if legacy["fec_id"].duplicated().any() or legacy["donor_key"].duplicated().any():
        raise ValueError("A committee key must belong to exactly one FEC ID")
    registered = legacy.set_index("fec_id")["donor_key"].to_dict()
    for cid in set(ids[candidates]) - registered.keys():
        registered[cid] = build_group_key(f"CCM|{cid}")
    if len(set(registered.values())) != len(registered):
        raise ValueError("Two FEC IDs would share a key")
    result.loc[candidates] = ids[candidates].map(registered)
    if set(result[candidates]) & set(result[~candidates]):
        raise ValueError("A candidate committee key conflicts with a name-only organization")
    return result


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
    for new in set(new_keys) - set(rename):
        if new in taken:
            rename[new] = build_group_key(f"split|{new}")
    return new_keys.map(lambda key: rename.get(key, key)), sorted(set(pairs["old"]) - taken)


def find_held_keys(identity_rules: IdentityRules) -> set[str]:
    """Return the donor keys of the held groups."""
    groups = set(identity_rules.held_filings.values()) | set(identity_rules.held_addresses.values())
    return {build_hold_key(group) for group in groups - identity_rules.joint_groups}


def check_separated_filings(df: pd.DataFrame, identity_rules: IdentityRules) -> None:
    """Reject joins between explicitly separated filing anchors."""
    assigned = dict(zip(df["sub_id"], df["donor_key"], strict=True))
    for a, b in identity_rules.separate_filings:
        if a in assigned and assigned[a] == assigned.get(b):
            raise ValueError(f"Separated filings {a} and {b} were joined under {assigned[a]}")


def validate_donors(df: pd.DataFrame, identity_rules: IdentityRules) -> None:
    """Stop on a donor with JR and SR, or separated."""
    if df.groupby("donor_key")["entity_type"].nunique().gt(1).any():
        raise ValueError("A donor key cannot span different entity types")
    people = df[df["entity_type"].eq("INDIVIDUAL")]
    suffixes = people[people["_generational_suffix"] != ""].groupby("donor_key")["_generational_suffix"].nunique()
    conflicts = suffixes[suffixes > 1]
    if not conflicts.empty:
        raise ValueError(f"JR/SR identity guard rejected donor(s): {', '.join(conflicts.index[:3])}")
    check_separated_filings(df, identity_rules)
    for donor_key, filings in people.groupby("donor_key"):
        pair = find_separated_places(filings, identity_rules)
        if pair:
            raise ValueError(f"Donor identity rules joined a separation pair under {donor_key}: {pair}")


def find_separated_places(filings: pd.DataFrame, identity_rules: IdentityRules) -> tuple | None:
    """Return two places of these filings kept apart, or None."""
    for place_a, place_b in combinations(sorted(set(read_filed_places(filings))), 2):
        if are_places_kept_apart({place_a}, {place_b}, identity_rules):
            return place_a, place_b
    return None


def are_places_kept_apart(places_a: set, places_b: set, identity_rules: IdentityRules) -> bool:
    """Say whether a separate row names a place per side."""
    for place_a in places_a:
        for place_b in places_b:
            in_city = frozenset(((*place_a[:3], ""), (*place_b[:3], "")))
            if (
                frozenset((place_a[0], place_b[0])) in identity_rules.separate_names
                or in_city in identity_rules.separate_places
                or frozenset((place_a, place_b)) in identity_rules.separate_places
            ):
                return True
    return False


def are_filings_kept_apart(filings_a: pd.DataFrame, filings_b: pd.DataFrame, identity_rules: IdentityRules) -> bool:
    """Say whether a separate row keeps two sides apart."""
    return are_places_kept_apart(set(read_filed_places(filings_a)), set(read_filed_places(filings_b)), identity_rules)
