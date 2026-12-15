"""Compare two cleaned files filing by filing: who changed owner, what changed, what is new.

Both files are read as text, so a value compares as the file shows it. A filing is "old" when its sub_id is in
both files. Only filings confirmed in both files take part in joins, splits and renames: a held filing counts
toward nobody. A filing whose status changed is listed on its own (status_change_rows), and a held filing that
now counts for an earlier donor is a join.
"""

from itertools import combinations

import pandas as pd

from fec.matching.identity_rules import IdentityRules, identities_must_stay_separate, resolve_donor_key
from fec.matching.matcher import is_reviewed_name
from fec.matching.proof import proof_of_filings, share_proof
from fec.matching.scoring import Profile

# The columns that tell a donor's filings apart in the evidence of a join or a split.
EVIDENCE_COLUMNS = ("contributor_name", "contributor_city", "contributor_state", "contributor_zip")


def money(df: pd.DataFrame) -> pd.Series:
    """Return the amount of each filing as a number (0 when it cannot be read)."""
    return pd.to_numeric(df["contribution_receipt_amount"], errors="coerce").fillna(0.0)


def old_filing_keys(before: pd.DataFrame, after: pd.DataFrame) -> pd.DataFrame:
    """Return the donor key before and after of every old filing confirmed in both files, by sub_id."""
    old = before.index.intersection(after.index)
    keys = pd.DataFrame({"before": before.loc[old, "donor_key"], "after": after.loc[old, "donor_key"]})
    confirmed = before.loc[old, "identity_status"].eq("confirmed") & after.loc[old, "identity_status"].eq("confirmed")
    return keys[confirmed]


def find_joins(keys: pd.DataFrame) -> list[tuple[str, list[str]]]:
    """Find each key that now holds the old filings of two or more earlier keys: (key, earlier keys)."""
    joins = []
    for after_key, group in keys.groupby("after"):
        earlier = sorted(group["before"].unique())
        if len(earlier) > 1:
            joins.append((after_key, earlier))
    return joins


def find_splits(keys: pd.DataFrame) -> list[tuple[str, list[str]]]:
    """Find each earlier key whose old filings now sit under two or more keys: (earlier key, keys now)."""
    splits = []
    for before_key, group in keys.groupby("before"):
        now = sorted(group["after"].unique())
        if len(now) > 1:
            splits.append((before_key, now))
    return splits


def find_renames(keys: pd.DataFrame) -> list[tuple[str, str]]:
    """Find each earlier key whose old filings all moved to one new key that holds no other earlier key."""
    renames = []
    for before_key, group in keys.groupby("before"):
        now = group["after"].unique()
        if len(now) == 1 and now[0] != before_key and set(keys.loc[keys["after"].eq(now[0]), "before"]) == {before_key}:
            renames.append((before_key, now[0]))
    return renames


def keys_named_by_rules(identity_rules: IdentityRules) -> set[str]:
    """Return every donor key a merge_keys or donor_name row of donor_identity_rules.csv names."""
    return set(identity_rules.key_merges) | set(identity_rules.key_merges.values()) | set(identity_rules.donor_names)


def is_reviewed_join(earlier_keys: list[str], key_merges: dict[str, str]) -> bool:
    """Tell whether merge_keys rows of donor_identity_rules.csv join these earlier keys into one."""
    return len({resolve_donor_key(key, key_merges) for key in earlier_keys}) == 1


def _profiles(df: pd.DataFrame) -> list[Profile]:
    places = df[list(EVIDENCE_COLUMNS)].drop_duplicates()
    return [
        Profile(name=name, city=city, state=state, zip5=zip_code[:5])
        for name, city, state, zip_code in places.itertuples(index=False)
    ]


def is_reviewed_split(after: pd.DataFrame, keys_now: list[str], identity_rules: IdentityRules) -> bool:
    """Tell whether a separate row of donor_identity_rules.csv keeps two of these keys apart."""
    sides = [_profiles(after[after["donor_key"].eq(key)]) for key in keys_now]
    for number, side in enumerate(sides):
        for other_side in sides[number + 1 :]:
            for person in side:
                if any(identities_must_stay_separate(person, other, identity_rules) for other in other_side):
                    return True
    return False


def describe_donor(filings: pd.DataFrame) -> str:
    """Write what a donor's filings say: names, places with ZIP5, employers."""
    names = sorted(set(filings["contributor_name"]))
    places = filings["contributor_city"] + " " + filings["contributor_state"] + " " + filings["contributor_zip"].str[:5]
    employers = sorted(set(filings["contributor_employer"]) - {""})
    return f"{' / '.join(names)}; {' / '.join(sorted(set(places)))}; {' / '.join(employers) or 'no employer'}"


def describe_keys(df: pd.DataFrame, keys: list[str]) -> str:
    """Write the evidence of each key in turn, each starting with the key."""
    return " || ".join(f"{key}: {describe_donor(df[df['donor_key'].eq(key)])}" for key in keys)


def join_rows(before: pd.DataFrame, after: pd.DataFrame, keys: pd.DataFrame, key_merges: dict[str, str]) -> list[dict]:
    """List every join of earlier keys, with the evidence of each earlier key and whether a row reviews it."""
    rows = []
    for after_key, earlier in find_joins(keys):
        filings = after[after["donor_key"].eq(after_key)]
        rows.append(
            {
                "kind": "joined",
                "donor_key": after_key,
                "name": filings["contributor_name"].iloc[0],
                "column": "donor_key",
                "before": " + ".join(earlier),
                "after": after_key,
                "filings": len(filings),
                "money": money(filings).sum(),
                "evidence": describe_keys(before, earlier),
                "reviewed": "yes" if is_reviewed_join(earlier, key_merges) else "no",
            }
        )
    return rows


def keys_share_proof(after: pd.DataFrame, keys_now: list[str]) -> bool:
    """Tell whether two of these donors share a street, a ZIP5 or an employer in their filings now."""
    proofs = [proof_of_filings(after[after["donor_key"].eq(key)]) for key in keys_now]
    return any(share_proof(proof_a, proof_b) for proof_a, proof_b in combinations(proofs, 2))


def _split_review(after: pd.DataFrame, keys_now: list[str], identity_rules: IdentityRules) -> str:
    if is_reviewed_split(after, keys_now, identity_rules):
        return "yes"
    # The owner's rule of 2026-12-14: donors that share no street, ZIP5 or employer stay apart until a person
    # reads them (identity_proposals.csv). Donors that share one were split by something else: a person decides.
    if keys_share_proof(after, keys_now):
        return "no"
    return "no shared proof"


def split_rows(
    before: pd.DataFrame, after: pd.DataFrame, keys: pd.DataFrame, identity_rules: IdentityRules
) -> list[dict]:
    """List every split of an earlier key, with the evidence of each key now and whether a row reviews it.

    A split whose keys share no street, ZIP5 or employer is marked "no shared proof": kept apart by rule, waiting
    for a merge_keys row from the owner. A split whose keys share one needs a reviewed row.
    """
    rows = []
    for before_key, now in find_splits(keys):
        filings = before[before["donor_key"].eq(before_key)]
        rows.append(
            {
                "kind": "split",
                "donor_key": before_key,
                "name": filings["contributor_name"].iloc[0],
                "column": "donor_key",
                "before": before_key,
                "after": " + ".join(now),
                "filings": len(filings),
                "money": money(filings).sum(),
                "evidence": describe_keys(after, now),
                "reviewed": _split_review(after, now, identity_rules),
            }
        )
    return rows


def rename_rows(
    before: pd.DataFrame, after: pd.DataFrame, keys: pd.DataFrame, identity_rules: IdentityRules
) -> list[dict]:
    """List every earlier key whose filings all moved to one new key.

    A rename moves no filing between donors, so it needs no review, unless a row of donor_identity_rules.csv names
    the old key: that row no longer reaches the donor until it names the new key.
    """
    named = keys_named_by_rules(identity_rules)
    rows = []
    for before_key, after_key in find_renames(keys):
        filings = after[after["donor_key"].eq(after_key)]
        rows.append(
            {
                "kind": "renamed",
                "donor_key": after_key,
                "name": filings["contributor_name"].iloc[0],
                "column": "donor_key",
                "before": before_key,
                "after": after_key,
                "filings": len(filings),
                "money": money(filings).sum(),
                "evidence": describe_donor(filings),
                "reviewed": "no" if before_key in named else "",
            }
        )
    return rows


def status_change_rows(before: pd.DataFrame, after: pd.DataFrame, key_merges: dict[str, str]) -> list[dict]:
    """List the old filings whose identity status changed, per donor key before and after.

    A held filing now confirmed under the key of an earlier donor joins that donor: it needs a merge_keys row
    joining its held key and the donor's, as a join does. A filing held now counts toward nobody: it is listed.
    """
    old = before.index.intersection(after.index)
    changed = old[before.loc[old, "identity_status"].ne(after.loc[old, "identity_status"])]
    earlier_donors = set(before.loc[before["identity_status"].eq("confirmed"), "donor_key"])
    frame = pd.DataFrame(
        {
            "kind": before.loc[changed, "identity_status"] + " to " + after.loc[changed, "identity_status"],
            "before": before.loc[changed, "donor_key"],
            "after": after.loc[changed, "donor_key"],
        }
    )
    rows = []
    for (kind, before_key, after_key), group in frame.groupby(["kind", "before", "after"]):
        filings = after.loc[group.index]
        reviewed = ""
        if kind == "held to confirmed" and after_key in earlier_donors:
            reviewed = "yes" if is_reviewed_join([before_key, after_key], key_merges) else "no"
        rows.append(
            {
                "kind": kind,
                "donor_key": after_key,
                "name": filings["contributor_name"].iloc[0],
                "column": "identity_status",
                "before": before_key,
                "after": after_key,
                "filings": len(filings),
                "money": money(filings).sum(),
                "evidence": " / ".join(group.index[:10]),
                "reviewed": reviewed,
            }
        )
    return rows


def removed_rows(before: pd.DataFrame, after: pd.DataFrame) -> list[dict]:
    """List, per earlier donor, the filings no longer in the file (the FEC replaced or withdrew them)."""
    removed = before.loc[before.index.difference(after.index)]
    rows = []
    for donor_key, filings in removed.groupby("donor_key"):
        rows.append(
            {
                "kind": "removed",
                "donor_key": donor_key,
                "name": filings["contributor_name"].iloc[0],
                "filings": len(filings),
                "money": money(filings).sum(),
                "evidence": " / ".join(filings.index[:10]),
            }
        )
    return rows


def unanchored_new_filing_rows(before: pd.DataFrame, after: pd.DataFrame, identity_rules: IdentityRules) -> list[dict]:
    """List each new place of an earlier donor that shares no street, ZIP5 or employer with the donor's others.

    A place is a name in a city and state, as matching builds a profile: a new filing at a place the donor already
    filed from joins nothing. A new place joins only on proof, or on a merge_keys or merge_names row.
    """
    earlier_keys = set(before.loc[before["identity_status"].eq("confirmed"), "donor_key"])
    added = after.loc[after.index.difference(before.index)]
    joined = added[
        added["entity_type"].eq("INDIVIDUAL")
        & added["identity_status"].eq("confirmed")
        & added["donor_key"].isin(earlier_keys)
    ]
    reviewed_keys = set(identity_rules.key_merges) | set(identity_rules.key_merges.values())
    rows = []
    for (donor_key, name, city, state), new_filings in joined.groupby(
        ["donor_key", "contributor_name", "contributor_city", "contributor_state"]
    ):
        donor = after[after["donor_key"].eq(donor_key)]
        at_place = (
            donor["contributor_name"].eq(name)
            & donor["contributor_city"].eq(city)
            & donor["contributor_state"].eq(state)
        )
        if at_place.sum() > len(new_filings) or share_proof(
            proof_of_filings(donor[at_place]), proof_of_filings(donor[~at_place])
        ):
            continue
        name_merged = any(is_reviewed_name(name, state, group) for group in identity_rules.name_merges.values())
        reviewed = donor_key in reviewed_keys or name_merged
        rows.append(
            {
                "kind": "new filing, no shared street, ZIP or employer",
                "donor_key": donor_key,
                "name": name,
                "column": "sub_id",
                "after": " / ".join(new_filings.index[:10]),
                "filings": len(new_filings),
                "money": money(new_filings).sum(),
                "evidence": f"new: {describe_donor(new_filings)} || earlier: {describe_donor(donor[~at_place])}",
                "reviewed": "yes" if reviewed else "no",
            }
        )
    return rows


def changed_value_rows(before: pd.DataFrame, after: pd.DataFrame) -> list[dict]:
    """List, per donor, column and change, the old filings that show another value now."""
    old = before.index.intersection(after.index)
    # A change of donor key or of identity status is listed by the identity rows above.
    columns = [
        column
        for column in before.columns
        if column in after.columns and column not in ("donor_key", "identity_status")
    ]
    rows = []
    for column in columns:
        changed = old[before.loc[old, column].ne(after.loc[old, column])]
        if changed.empty:
            continue
        frame = pd.DataFrame(
            {
                "donor_key": after.loc[changed, "donor_key"],
                "name": after.loc[changed, "contributor_name"],
                "before": before.loc[changed, column],
                "after": after.loc[changed, column],
                "money": money(after.loc[changed]),
            }
        )
        for (donor_key, name, old_value, new_value), group in frame.groupby(["donor_key", "name", "before", "after"]):
            rows.append(
                {
                    "kind": "old filing",
                    "donor_key": donor_key,
                    "name": name,
                    "column": column,
                    "before": old_value,
                    "after": new_value,
                    "filings": len(group),
                    "money": group["money"].sum(),
                    "evidence": " / ".join(group.index[:10]),
                }
            )
    return rows


def new_filing_rows(before: pd.DataFrame, after: pd.DataFrame) -> list[dict]:
    """Sum up, per committee, the new filings of earlier donors and the donors seen for the first time."""
    added = after.loc[after.index.difference(before.index)]
    known = added["donor_key"].isin(set(before["donor_key"]))
    rows = []
    for kind, filings in (("new filings of earlier donors", added[known]), ("new donors", added[~known])):
        for committee, group in filings.groupby("recipient_committee"):
            rows.append(
                {
                    "kind": kind,
                    "name": committee,
                    "filings": len(group),
                    "money": money(group).sum(),
                    "evidence": f"{group['donor_key'].nunique():,} donors",
                }
            )
    return rows
