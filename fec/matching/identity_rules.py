"""The reviewed rows of identity_rules.csv about who a donor is, and the checks matching reads them by.

merge_keys    the donors of two filings (sub_id_a, sub_id_b) are one person; a row whose review_status is proposed
              has not been read by a person: it joins nobody and waits in identity_proposals.csv
separate      two names, optionally at a place, are different people
hold          one filing belongs to no confirmed donor
hold_address  a name at a street and ZIP belongs to no confirmed donor
donor_name    the donor of one filing (anchor_sub_id), who files two forms of their name, is shown under canonical_name

A row about one donor names a filing of theirs, never a donor key: a key is a name the run gives, and a filing
stays the same filing from one run to the next (pull.py moves the anchor when the FEC re-issues it).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations
from typing import TYPE_CHECKING

import pandas as pd

from fec.common.log import get_logger
from fec.common.text import upper_single_spaced

if TYPE_CHECKING:
    from fec.matching.scoring import Profile

logger = get_logger(__name__)

# The actions read here; the name_fix and entity_type rows are read with the names (fec/cleaning/contributor_names).
_ACTIONS = ("merge_keys", "separate", "hold", "hold_address", "donor_name")


def _build_identity(name: str, city: str, state: str, zip5: str = "") -> str:
    parts = (name, city, state, zip5) if zip5 else (name, city, state)
    return "|".join(map(upper_single_spaced, parts))


def _load_separations(rows: list[dict]) -> tuple[set[frozenset[str]], set[frozenset[str]]]:
    name_pairs, identity_pairs = set(), set()
    for row in rows:
        name_a, name_b = upper_single_spaced(row["name_a"]), upper_single_spaced(row["name_b"])
        place_a = (upper_single_spaced(row.get("city_a")), upper_single_spaced(row.get("state_a")))
        place_b = (upper_single_spaced(row.get("city_b")), upper_single_spaced(row.get("state_b")))
        if not all(place_a + place_b):
            name_pairs.add(frozenset((name_a, name_b)))
            continue
        # A row with two ZIPs names two profiles (one name in one ZIP5); a row without them, every ZIP of each city.
        zip_a, zip_b = upper_single_spaced(row.get("zip_a"))[:5], upper_single_spaced(row.get("zip_b"))[:5]
        if not (zip_a and zip_b):
            zip_a, zip_b = "", ""
        identity_pairs.add(
            frozenset((_build_identity(name_a, *place_a, zip_a), _build_identity(name_b, *place_b, zip_b)))
        )
    return name_pairs, identity_pairs


@dataclass(frozen=True)
class IdentityRules:
    """The reviewed donor identity rules, as build_identity_rules reads them; a test may give its own."""

    # Names, and names at a place (at a ZIP5 when the row gives two), that are different people (separate rows).
    separate_names: frozenset[frozenset[str]] = frozenset()
    separate_identities: frozenset[frozenset[str]] = frozenset()
    # Two filings whose donors are one person (merge_keys rows): matching joins them before keys are named.
    merges: tuple[tuple[str, str], ...] = ()
    # The merge_keys rows nobody has read (review_status proposed), each as the row: listed, never applied.
    proposed_merges: tuple[dict, ...] = ()
    # A filing -> the one name its donor is shown under (LAST, FIRST) when their filings carry two forms of it.
    donor_names: dict[str, str] = field(default_factory=dict)
    # sub_id -> hold group, and (name, street, zip5) -> hold group for later filings too.
    held_filings: dict[str, str] = field(default_factory=dict)
    held_addresses: dict[tuple[str, str, str], str] = field(default_factory=dict)


def _read_donor_names(rows: list[dict]) -> dict[str, str]:
    names = {}
    for row in rows:
        sub_id, name = row["anchor_sub_id"], upper_single_spaced(row["canonical_name"])
        if not all(part.strip() for part in name.split(",")) or name.count(",") != 1:
            raise ValueError(f"The donor_name row of filing {sub_id} names no LAST, FIRST")
        names[sub_id] = name
    return names


def build_identity_rules(rows: list[dict]) -> IdentityRules:
    """Read the rows of identity_rules.csv (fec.rules.read_rule_rows) about who a donor is."""
    by_action = {action: [row for row in rows if row["action"] == action] for action in _ACTIONS}
    if any(row["canonical_name"] for row in by_action["merge_keys"]):
        raise ValueError("A merge_keys row names no canonical_name: a committee's name is a name_fix row")
    proposed = [row for row in by_action["merge_keys"] if row["review_status"] == "proposed"]
    if proposed:
        logger.info(
            "%s merge_keys rows are proposals nobody has read: not applied (identity_proposals.csv)", len(proposed)
        )
    separate_names, separate_identities = _load_separations(by_action["separate"])
    return IdentityRules(
        separate_names=frozenset(separate_names),
        separate_identities=frozenset(separate_identities),
        merges=tuple(
            (row["sub_id_a"], row["sub_id_b"]) for row in by_action["merge_keys"] if row["review_status"] != "proposed"
        ),
        proposed_merges=tuple(proposed),
        donor_names=_read_donor_names(by_action["donor_name"]),
        held_filings={row["sub_id"]: row["group"] for row in by_action["hold"]},
        held_addresses={
            (
                upper_single_spaced(row["name_a"]),
                upper_single_spaced(row["street_a"]),
                upper_single_spaced(row["zip_a"])[:5],
            ): row["group"]
            for row in by_action["hold_address"]
        },
    )


def held_groups(df: pd.DataFrame, rules: IdentityRules) -> pd.Series:
    """Return a hold rule's group per row: by sub_id, else by name, street and ZIP."""
    groups = df["sub_id"].astype(str).str.strip().map(rules.held_filings).fillna("")
    places = zip(
        df["contributor_name"].map(upper_single_spaced),
        df["contributor_street_1"].map(upper_single_spaced),
        df["contributor_zip"].map(upper_single_spaced).str[:5],
        strict=True,
    )
    by_place = pd.Series([rules.held_addresses.get(place, "") for place in places], index=df.index)
    return groups.where(groups != "", by_place)


def _places_kept_apart(place_a: tuple[str, ...], place_b: tuple[str, ...], rules: IdentityRules) -> bool:
    """Tell whether a separate row names these two (name, city, state, ZIP5) as different people."""
    if frozenset((place_a[0], place_b[0])) in rules.separate_names:
        return True
    in_city = frozenset((_build_identity(*place_a[:3]), _build_identity(*place_b[:3])))
    in_zip = frozenset((_build_identity(*place_a), _build_identity(*place_b)))
    return in_city in rules.separate_identities or in_zip in rules.separate_identities


def _any_places_kept_apart(places_a: set, places_b: set, rules: IdentityRules) -> bool:
    return any(_places_kept_apart(place_a, place_b, rules) for place_a in places_a for place_b in places_b)


def identities_must_stay_separate(person_a: Profile, person_b: Profile, rules: IdentityRules) -> bool:
    """Tell whether a separate row names a filed name and place of each profile: they are different people."""
    return _any_places_kept_apart(person_a.places, person_b.places, rules)


def filed_places(filings: pd.DataFrame) -> pd.Series:
    """Return each filing's (name, city, state, ZIP5), the place a separate row is read against."""
    columns = ["contributor_name", "contributor_city", "contributor_state", "contributor_zip"]
    places = filings[columns].map(upper_single_spaced)
    return pd.Series(
        list(zip(places.iloc[:, 0], places.iloc[:, 1], places.iloc[:, 2], places.iloc[:, 3].str[:5], strict=True)),
        index=filings.index,
        dtype=object,
    )


def filings_kept_apart(filings_a: pd.DataFrame, filings_b: pd.DataFrame, rules: IdentityRules) -> bool:
    """Tell whether a separate row names a name and place of each side: the two sides are different people."""
    return _any_places_kept_apart(set(filed_places(filings_a)), set(filed_places(filings_b)), rules)


def separated_places_in(filings: pd.DataFrame, rules: IdentityRules) -> tuple | None:
    """Return two names and places of these filings that a separate row keeps apart, or None."""
    for place_a, place_b in combinations(sorted(set(filed_places(filings))), 2):
        if _places_kept_apart(place_a, place_b, rules):
            return place_a, place_b
    return None
