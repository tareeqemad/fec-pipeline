"""The reviewed rows of identity_rules.csv about who a donor is, and the separate rows read against filings.

merge_keys    the donors of two filings (sub_id_a, sub_id_b) are one person; a row whose review_status is proposed
              has not been read by a person: it joins nobody and waits in identity_proposals.csv
separate      two names, optionally at a place (a city, or two ZIP5s), are different people
hold          one filing belongs to no confirmed donor
hold_address  a name at a street and ZIP belongs to no confirmed donor
donor_name    the donor of one filing (anchor_sub_id), who files two forms of their name, is shown under canonical_name

A row about one donor names a filing of theirs, never a donor key: a key is a name the run gives, and a filing
stays the same filing from one run to the next (pull.py moves the anchor when the FEC re-issues it).
"""

from dataclasses import dataclass, field
from itertools import combinations

import pandas as pd

from fec.common.log import get_logger
from fec.common.text import upper_single_spaced

logger = get_logger(__name__)


@dataclass(frozen=True)
class IdentityRules:
    """The reviewed donor identity rules, as build_identity_rules reads them; a test may give its own."""

    # Two names that are different people, and two places that are: (name, city, state, ZIP5 or '' for the city).
    separate_names: frozenset[frozenset[str]] = frozenset()
    separate_places: frozenset[frozenset[tuple]] = frozenset()
    # Two filings whose donors are one person (merge_keys rows): matching joins them before keys are named.
    merges: tuple[tuple[str, str], ...] = ()
    # The merge_keys rows nobody has read (review_status proposed), each as the row: listed, never applied.
    proposed_merges: tuple[dict, ...] = ()
    # A filing -> the one name its donor is shown under (LAST, FIRST) when their filings carry two forms of it.
    donor_names: dict[str, str] = field(default_factory=dict)
    # sub_id -> hold group, and (name, street, zip5) -> hold group for later filings too.
    held_filings: dict[str, str] = field(default_factory=dict)
    held_addresses: dict[tuple[str, str, str], str] = field(default_factory=dict)


def build_identity_rules(rows: list[dict]) -> IdentityRules:
    """Read the rows of identity_rules.csv (fec.rules.read_rule_rows) about who a donor is."""
    of = {action: [row for row in rows if row["action"] == action] for action in ("merge_keys", "separate")}
    if any(row["canonical_name"] for row in of["merge_keys"]):
        raise ValueError("A merge_keys row names no canonical_name: a committee's name is a name_fix row")
    proposed = [row for row in of["merge_keys"] if row["review_status"] == "proposed"]
    if proposed:
        logger.info(
            "%s merge_keys rows are proposals nobody has read: not applied (identity_proposals.csv)", len(proposed)
        )
    separate_names, separate_places = set(), set()
    for row in of["separate"]:
        side_a, side_b = (_separate_place(row, side) for side in ("a", "b"))
        if all(side_a[1:3] + side_b[1:3]):
            # A row with two ZIPs names two profiles (one name in one ZIP5); a row without them, every ZIP of each city.
            if not (side_a[3] and side_b[3]):
                side_a, side_b = (*side_a[:3], ""), (*side_b[:3], "")
            separate_places.add(frozenset((side_a, side_b)))
        else:
            separate_names.add(frozenset((side_a[0], side_b[0])))
    donor_names = {}
    for row in rows:
        if row["action"] == "donor_name":
            name = upper_single_spaced(row["canonical_name"])
            if name.count(",") != 1 or not all(part.strip() for part in name.split(",")):
                raise ValueError(f"The donor_name row of filing {row['anchor_sub_id']} names no LAST, FIRST")
            donor_names[row["anchor_sub_id"]] = name
    return IdentityRules(
        separate_names=frozenset(separate_names),
        separate_places=frozenset(separate_places),
        merges=tuple(
            (row["sub_id_a"], row["sub_id_b"]) for row in of["merge_keys"] if row["review_status"] != "proposed"
        ),
        proposed_merges=tuple(proposed),
        donor_names=donor_names,
        held_filings={row["sub_id"]: row["group"] for row in rows if row["action"] == "hold"},
        held_addresses={
            (
                upper_single_spaced(row["name_a"]),
                upper_single_spaced(row["street_a"]),
                upper_single_spaced(row["zip_a"])[:5],
            ): row["group"]
            for row in rows
            if row["action"] == "hold_address"
        },
    )


def _separate_place(row: dict, side: str) -> tuple[str, str, str, str]:
    parts = (row[f"name_{side}"], row.get(f"city_{side}"), row.get(f"state_{side}"), row.get(f"zip_{side}"))
    name, city, state, zip_code = map(upper_single_spaced, parts)
    return name, city, state, zip_code[:5]


def filed_places(filings: pd.DataFrame) -> pd.Series:
    """Return each filing's (name, city, state, ZIP5), the place a separate row is read against."""
    columns = ["contributor_name", "contributor_city", "contributor_state", "contributor_zip"]
    places = filings[columns].map(upper_single_spaced)
    places["contributor_zip"] = places["contributor_zip"].str[:5]
    return pd.Series(list(places.itertuples(index=False, name=None)), index=filings.index, dtype=object)


def places_kept_apart(places_a: set, places_b: set, rules: IdentityRules) -> bool:
    """Tell whether a separate row names a place of each side (filed_places): they are different people."""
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
    """Tell whether a separate row names a name and place of each side: the two sides are different people."""
    return places_kept_apart(set(filed_places(filings_a)), set(filed_places(filings_b)), rules)


def separated_places_in(filings: pd.DataFrame, rules: IdentityRules) -> tuple | None:
    """Return two names and places of these filings that a separate row keeps apart, or None."""
    for place_a, place_b in combinations(sorted(set(filed_places(filings))), 2):
        if places_kept_apart({place_a}, {place_b}, rules):
            return place_a, place_b
    return None
