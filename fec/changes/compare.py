"""Compare two cleaned files filing by filing: who changed owner, what changed, what is new.

Both files are read as text, so a value compares as the file shows it. A filing is "old" when its sub_id is in
both files. Only confirmed filings take part in the identity comparison: a held or unresolved filing counts toward
nobody, and a change of its status is listed with the other changed columns.
"""

import pandas as pd

from fec.matching.identity_rules import identities_must_stay_separate, resolve_donor_key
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


def is_reviewed_join(earlier_keys: list[str]) -> bool:
    """Tell whether merge_keys rows of donor_identity_rules.csv join these earlier keys into one."""
    return len({resolve_donor_key(key) for key in earlier_keys}) == 1


def _profiles(df: pd.DataFrame) -> list[Profile]:
    places = df[list(EVIDENCE_COLUMNS)].drop_duplicates()
    return [
        Profile(name=name, city=city, state=state, zip5=zip_code[:5])
        for name, city, state, zip_code in places.itertuples(index=False)
    ]


def is_reviewed_split(after: pd.DataFrame, keys_now: list[str]) -> bool:
    """Tell whether a separate row of donor_identity_rules.csv keeps two of these keys apart."""
    sides = [_profiles(after[after["donor_key"].eq(key)]) for key in keys_now]
    for number, side in enumerate(sides):
        for other_side in sides[number + 1 :]:
            for person in side:
                if any(identities_must_stay_separate(person, other) for other in other_side):
                    return True
    return False


def is_proposed_split(keys_now: list[str], proposed_pairs: set[frozenset[str]]) -> bool:
    """Tell whether identity_proposals.csv lists pairs linking all these keys: kept apart for want of proof."""
    linked = {keys_now[0]}
    added = True
    while added:
        added = False
        for key in keys_now:
            if key not in linked and any(frozenset((key, other)) in proposed_pairs for other in linked):
                linked.add(key)
                added = True
    return len(linked) == len(keys_now)


def describe_donor(filings: pd.DataFrame) -> str:
    """Write what a donor's filings say: names, places with ZIP5, employers."""
    names = sorted(set(filings["contributor_name"]))
    places = filings["contributor_city"] + " " + filings["contributor_state"] + " " + filings["contributor_zip"].str[:5]
    employers = sorted(set(filings["contributor_employer"]) - {""})
    return f"{' / '.join(names)}; {' / '.join(sorted(set(places)))}; {' / '.join(employers) or 'no employer'}"


def describe_keys(df: pd.DataFrame, keys: list[str]) -> str:
    """Write the evidence of each key in turn, each starting with the key."""
    return " || ".join(f"{key}: {describe_donor(df[df['donor_key'].eq(key)])}" for key in keys)


def join_rows(before: pd.DataFrame, after: pd.DataFrame, keys: pd.DataFrame) -> list[dict]:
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
                "reviewed": "yes" if is_reviewed_join(earlier) else "no",
            }
        )
    return rows


def _split_review(after: pd.DataFrame, keys_now: list[str], proposed_pairs: set[frozenset[str]]) -> str:
    if is_reviewed_split(after, keys_now):
        return "yes"
    # The owner's rule of 2026-12-14: donors not proven to be one person stay apart until a person reads them.
    if is_proposed_split(keys_now, proposed_pairs):
        return "proposal"
    return "no"


def split_rows(
    before: pd.DataFrame, after: pd.DataFrame, keys: pd.DataFrame, proposed_pairs: set[frozenset[str]]
) -> list[dict]:
    """List every split of an earlier key, with the evidence of each key now and whether a row reviews it.

    A split whose keys identity_proposals.csv lists as sharing no proof is marked "proposal": kept apart by rule,
    waiting for a merge_keys row from the owner. Any other split needs a reviewed row.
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
                "reviewed": _split_review(after, now, proposed_pairs),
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


def _shares_an_anchor(filing: pd.Series, old_filings: pd.DataFrame) -> bool:
    # A shared street, ZIP5 or employer; an employer counts only when the filing names one it works at.
    if filing["contributor_street_1"] and filing["contributor_street_1"] in set(old_filings["contributor_street_1"]):
        return True
    zip5 = filing["contributor_zip"][:5]
    if zip5 and zip5 in set(old_filings["contributor_zip"].str[:5]):
        return True
    employed = old_filings[old_filings["employer_status"].eq("active")]
    return filing["employer_status"] == "active" and filing["contributor_employer"] in set(
        employed["contributor_employer"]
    )


def unanchored_new_filing_rows(before: pd.DataFrame, after: pd.DataFrame) -> list[dict]:
    """List each new filing of a person joined to an earlier donor with no shared street, ZIP5 or employer."""
    earlier_keys = set(before.loc[before["identity_status"].eq("confirmed"), "donor_key"])
    added = after.loc[after.index.difference(before.index)]
    joined = added[
        added["entity_type"].eq("INDIVIDUAL")
        & added["identity_status"].eq("confirmed")
        & added["donor_key"].isin(earlier_keys)
    ]
    old = after.loc[after.index.intersection(before.index)]
    old_by_donor = dict(tuple(old.groupby("donor_key")))
    rows = []
    for sub_id in joined.index:
        filing = joined.loc[[sub_id]]
        old_filings = old_by_donor.get(filing["donor_key"].iloc[0])
        if old_filings is None or _shares_an_anchor(filing.iloc[0], old_filings):
            continue
        rows.append(
            {
                "kind": "new filing, no shared street, ZIP or employer",
                "donor_key": filing["donor_key"].iloc[0],
                "name": filing["contributor_name"].iloc[0],
                "column": "sub_id",
                "after": sub_id,
                "filings": 1,
                "money": money(filing).sum(),
                "evidence": f"new: {describe_donor(filing)} || earlier: {describe_donor(old_filings)}",
            }
        )
    return rows


def changed_value_rows(before: pd.DataFrame, after: pd.DataFrame) -> list[dict]:
    """List, per donor, column and change, the old filings that show another value now."""
    old = before.index.intersection(after.index)
    columns = [column for column in before.columns if column in after.columns and column != "donor_key"]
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
