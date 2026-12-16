"""Identity rules, donor keys, held filings and donor checks."""

import hashlib
from dataclasses import dataclass, field
from itertools import combinations

import pandas as pd

from fec.common import get_logger, rows_of, upper_single_spaced

logger = get_logger(__name__)


@dataclass(frozen=True)
class IdentityRules:
    """The reviewed donor identity rules."""

    separate_names: frozenset[frozenset[str]] = frozenset()
    separate_places: frozenset[frozenset[tuple]] = frozenset()
    merges: tuple[tuple[str, str], ...] = ()
    proposed_merges: tuple[dict, ...] = ()
    donor_names: dict[str, str] = field(default_factory=dict)
    held_filings: dict[str, str] = field(default_factory=dict)
    held_addresses: dict[tuple[str, str, str], str] = field(default_factory=dict)


def build_identity_rules(rows: list[dict]) -> IdentityRules:
    """Read the donor identity rows of identity_rules.csv."""
    merges = rows_of(rows, "merge_keys")
    named = [row["where"] for row in merges if row["canonical_name"]]
    if named:
        raise ValueError(f"{named[0]}: a merge_keys row names no canonical_name; a committee's name is a name_fix row")
    proposed = [row for row in merges if row["review_status"] == "proposed"]
    if proposed:
        logger.info(
            "%s merge_keys rows are proposals nobody has read: not applied (identity_proposals.csv)", len(proposed)
        )
    separate_names, separate_places = _separations(rows_of(rows, "separate"))
    return IdentityRules(
        separate_names=separate_names,
        separate_places=separate_places,
        merges=tuple((row["sub_id_a"], row["sub_id_b"]) for row in merges if row["review_status"] != "proposed"),
        proposed_merges=tuple(proposed),
        donor_names=_donor_names(rows_of(rows, "donor_name")),
        held_filings={row["sub_id"]: row["group"] for row in rows_of(rows, "hold")},
        held_addresses={_held_address(row): row["group"] for row in rows_of(rows, "hold_address")},
    )


def _separations(rows: list[dict]) -> tuple[frozenset, frozenset]:
    """Return the names, and the places, separate rows keep apart."""
    separate_names, separate_places = set(), set()
    for row in rows:
        side_a, side_b = (_separate_place(row, side) for side in ("a", "b"))
        if all(side_a[1:3] + side_b[1:3]):
            if not (side_a[3] and side_b[3]):
                side_a, side_b = (*side_a[:3], ""), (*side_b[:3], "")
            separate_places.add(frozenset((side_a, side_b)))
        else:
            separate_names.add(frozenset((side_a[0], side_b[0])))
    return frozenset(separate_names), frozenset(separate_places)


def _donor_names(rows: list[dict]) -> dict[str, str]:
    """Return the reviewed name of each donor_name row's filing."""
    donor_names = {}
    for row in rows:
        name = upper_single_spaced(row["canonical_name"])
        if name.count(",") != 1 or not all(part.strip() for part in name.split(",")):
            raise ValueError(
                f"{row['where']}: the donor_name row of filing {row['anchor_sub_id']} names no LAST, FIRST"
            )
        donor_names[row["anchor_sub_id"]] = name
    return donor_names


def _held_address(row: dict) -> tuple[str, str, str]:
    """Return the name, street and ZIP5 a hold_address row names."""
    return (
        upper_single_spaced(row["name_a"]),
        upper_single_spaced(row["street_a"]),
        upper_single_spaced(row["zip_a"])[:5],
    )


def _separate_place(row: dict, side: str) -> tuple[str, str, str, str]:
    """Return one side's name and place of a separate row."""
    parts = (row[f"name_{side}"], row.get(f"city_{side}"), row.get(f"state_{side}"), row.get(f"zip_{side}"))
    name, city, state, zip_code = map(upper_single_spaced, parts)
    return name, city, state, zip_code[:5]


def filed_places(filings: pd.DataFrame) -> pd.Series:
    """Return each filing's name, city, state and ZIP5."""
    columns = ["contributor_name", "contributor_city", "contributor_state", "contributor_zip"]
    places = filings[columns].map(upper_single_spaced)
    places["contributor_zip"] = places["contributor_zip"].str[:5]
    return pd.Series(list(places.itertuples(index=False, name=None)), index=filings.index, dtype=object)


def places_kept_apart(places_a: set, places_b: set, rules: IdentityRules) -> bool:
    """Say whether a separate row names a place per side."""
    for place_a in places_a:
        for place_b in places_b:
            in_city = frozenset(((*place_a[:3], ""), (*place_b[:3], "")))
            if (
                frozenset((place_a[0], place_b[0])) in rules.separate_names
                or in_city in rules.separate_places
                or frozenset((place_a, place_b)) in rules.separate_places
            ):
                return True
    return False


def filings_kept_apart(filings_a: pd.DataFrame, filings_b: pd.DataFrame, rules: IdentityRules) -> bool:
    """Say whether a separate row keeps two sides apart."""
    return places_kept_apart(set(filed_places(filings_a)), set(filed_places(filings_b)), rules)


def separated_places_in(filings: pd.DataFrame, rules: IdentityRules) -> tuple | None:
    """Return two places of these filings kept apart, or None."""
    for place_a, place_b in combinations(sorted(set(filed_places(filings))), 2):
        if places_kept_apart({place_a}, {place_b}, rules):
            return place_a, place_b
    return None


def group_key(text: str) -> str:
    """Return the key of a group named by text."""
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def held_groups(df: pd.DataFrame, rules: IdentityRules) -> pd.Series:
    """Return each filing's hold group, or empty."""
    groups = df["sub_id"].str.strip().map(rules.held_filings).fillna("")
    places = zip(
        df["contributor_name"].map(upper_single_spaced),
        df["contributor_street_1"].map(upper_single_spaced),
        df["contributor_zip"].map(upper_single_spaced).str[:5],
        strict=True,
    )
    by_place = pd.Series([rules.held_addresses.get(place, "") for place in places], index=df.index)
    return groups.where(groups != "", by_place)


def apply_donor_key(df: pd.DataFrame, matched_keys: pd.Series) -> None:
    """Write each matched filing's donor key."""
    df["donor_key"] = matched_keys
    others = df["entity_type"].ne("INDIVIDUAL")
    names = df.loc[others, "contributor_name"].map(
        lambda name: str(name or "").upper().replace(".", "").replace(" ", "").strip()
    )
    df.loc[others, "donor_key"] = names.map(group_key)


def keep_earlier_keys(df: pd.DataFrame, earlier: dict, skip: pd.Series) -> list[str]:
    """Give each group its earlier key; return unused keys."""
    people = df["entity_type"].eq("INDIVIDUAL") & ~skip
    new_keys = df.loc[people, "donor_key"]
    old_keys = df.loc[people, "sub_id"].map(earlier)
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
            rename[new] = group_key(f"split|{new}")
    df.loc[people, "donor_key"] = new_keys.map(lambda key: rename.get(key, key))
    return sorted(set(pairs["old"]) - taken)


def hold_unproven_filings(df: pd.DataFrame, groups: pd.Series, held_filings: dict[str, str]) -> None:
    """Give each held group its own key and status held."""
    held = groups != ""
    missing = len(set(held_filings) - set(df.loc[held, "sub_id"]))
    if missing:
        logger.warning("  %s held filings not in the data", missing)
    df.loc[held, "donor_key"] = ("HOLD|" + groups[held]).map(group_key)
    df.loc[held, "identity_status"] = "held"


def validate_donors(df: pd.DataFrame, rules: IdentityRules) -> None:
    """Stop on a donor with JR and SR, or separated."""
    people = df[df["entity_type"].eq("INDIVIDUAL")]
    suffixes = people[people["_generational_suffix"] != ""].groupby("donor_key")["_generational_suffix"].nunique()
    conflicts = suffixes[suffixes > 1]
    if not conflicts.empty:
        raise ValueError(f"JR/SR identity guard rejected donor(s): {', '.join(conflicts.index.astype(str)[:3])}")
    for donor_key, filings in people.groupby("donor_key"):
        pair = separated_places_in(filings, rules)
        if pair:
            raise ValueError(f"Donor identity rules joined a separation pair under {donor_key}: {pair}")
