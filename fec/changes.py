"""Compare the cleaned file with main and list changes."""

import argparse
import io
import subprocess
import tempfile
from collections import defaultdict
from itertools import combinations
from pathlib import Path

import pandas as pd

from fec import common, paths, publication, rules
from fec.match import keys, proof

logger = common.get_logger(__name__)

REPORT_COLUMNS = ["kind", "donor_key", "name", "column", "before", "after", "filings", "money", "evidence", "reviewed"]
FILINGS_SHOWN = 10  # sub_ids a report row shows as its evidence
HOLD_ACTIONS = (
    "hold",
    "hold_address",
    "joint_hold",
    "joint_hold_address",
)  # the rows of an earlier file changes.py reads

JOINED = "joined"
SPLIT = "split"
RENAMED = "renamed"
HELD_TO_CONFIRMED = "held to confirmed"
REMOVED = "removed"
NEW_PLACE = "new filing, no shared street, ZIP or employer"
OLD_FILING = "old filing"
NEW_FILINGS_OF_EARLIER_DONORS = "new filings of earlier donors"
NEW_DONORS = "new donors"

REVIEWED = "yes"
NOT_REVIEWED = "no"
NO_SHARED_PROOF = "no shared proof"


def main() -> None:
    """Compare, write both reports, stop on unreviewed changes."""
    arguments = _read_arguments()
    try:
        publication.require_complete()
        identity_rules = keys.build_identity_rules(rules.read_rule_rows(paths.IDENTITY_RULES))
        if arguments.base_file:
            before, earlier_name = read_cleaned(arguments.base_file), str(arguments.base_file)
            earlier_rules = identity_rules
        else:
            before, earlier_name = read_cleaned_from_git(arguments.base), f"{arguments.base} (git)"
            earlier_rules = read_identity_rules_from_git(arguments.base)
    except ValueError as error:
        logger.error("%s", error)
        raise SystemExit(1) from error
    after = read_cleaned(paths.CLEANED_FILINGS)
    rows_after, rows_before = f"{len(after):,}", f"{len(before):,}"
    logger.info(
        "Comparing %s (%s rows) with %s (%s rows)", paths.CLEANED_FILINGS.name, rows_after, earlier_name, rows_before
    )
    report = build_report(before, after, earlier_rules, identity_rules)
    waiting = report["reviewed"].eq(NO_SHARED_PROOF).sum()
    if waiting:
        logger.info("%s donors kept apart for want of proof wait for the owner (identity_proposals.csv)", waiting)
    summary = summarize(report)
    common.write_csv_atomic(report, paths.CHANGES_REPORT)
    common.write_csv_atomic(summary, paths.CHANGES_SUMMARY_REPORT)
    logger.info("%s", "No change." if summary.empty else summary.to_string(index=False))
    logger.info("Saved: %s, %s", paths.CHANGES_REPORT.name, paths.CHANGES_SUMMARY_REPORT.name)
    stop_on_unreviewed(report)


def _read_arguments() -> argparse.Namespace:
    """Read the command line arguments."""
    parser = argparse.ArgumentParser(description="List what the cleaned file changed since an earlier one")
    parser.add_argument("--base", default="main", help="git branch or commit holding the earlier cleaned file")
    parser.add_argument("--base-file", type=Path, help="an earlier cleaned file on disk, read with today's rules")
    return parser.parse_args()


def read_cleaned(source: Path | io.BytesIO) -> pd.DataFrame:
    """Read a cleaned file as text, indexed by sub_id."""
    return common.read_text_csv(source).set_index("sub_id")


def read_cleaned_from_git(revision: str) -> pd.DataFrame:
    """Read the cleaned file at a git branch or commit."""
    return read_cleaned(io.BytesIO(_show_from_git(revision, paths.CLEANED_FILINGS)))


def read_identity_rules_from_git(revision: str) -> keys.IdentityRules:
    """Read the hold rows of identity_rules.csv at a revision."""
    shown = pd.read_csv(io.BytesIO(_show_from_git(revision, paths.IDENTITY_RULES)), dtype=str, keep_default_na=False)
    held = shown[shown["action"].isin(HOLD_ACTIONS)]
    with tempfile.TemporaryDirectory() as folder:
        earlier = Path(folder) / paths.IDENTITY_RULES.name
        held.to_csv(earlier, index=False, lineterminator="\n")
        return keys.build_identity_rules(rules.read_rule_rows(earlier))


def _show_from_git(revision: str, file: Path) -> bytes:
    """Return a file's bytes at a git branch or commit."""
    path = file.relative_to(paths.PROJECT_ROOT).as_posix()
    shown = subprocess.run(
        ["git", "show", f"{revision}:{path}"], cwd=paths.PROJECT_ROOT, capture_output=True, check=False
    )
    if shown.returncode != 0:
        logger.error("Cannot read %s at %s: %s", path, revision, shown.stderr.decode().strip())
        raise SystemExit(1)
    return shown.stdout


def _align_amendments(before: pd.DataFrame, after: pd.DataFrame) -> pd.DataFrame:
    """Compare reissued transactions under their current filing IDs."""
    missing = before.index.difference(after.index)
    history = paths.REPLACED_FILINGS
    if missing.empty or not history.exists() or not history.stat().st_size:
        return before
    successors = {}
    for row in common.read_rows(history):
        old, new = row["old_sub_id"], row["new_sub_id"]
        if old in successors and successors[old] != new:
            raise ValueError(f"Conflicting successors for sub_id {old}")
        successors[old] = new
    renamed = {}
    for original in missing:
        seen = set()
        current = original
        while current in successors and current not in after.index:
            if current in seen:
                raise ValueError(f"Circular replacement for sub_id {original}")
            seen.add(current)
            current = successors[current]
        if current in after.index:
            renamed[original] = current
    aligned = before.rename(index=renamed)
    if not aligned.index.is_unique:
        raise ValueError("Several earlier filings share one replacement")
    return aligned


def build_report(
    before: pd.DataFrame,
    after: pd.DataFrame,
    earlier_rules: keys.IdentityRules,
    identity_rules: keys.IdentityRules,
) -> pd.DataFrame:
    """Compare two cleaned files and return the report rows."""
    before = _align_amendments(before, after)
    before = add_status_and_name(before, keys.find_held_keys(earlier_rules))
    after = add_status_and_name(after, keys.find_held_keys(identity_rules))
    earlier_per_key = _map_keys_of_confirmed(before, after, "after", "before")
    now_per_key = _map_keys_of_confirmed(before, after, "before", "after")
    joins = identity_rules.merges + tuple(
        (a, b) for a, b, _, _ in identity_rules.confirmed_aliases + identity_rules.recipient_aliases
    )
    reviewed = _group_reviewed_joins(before, after, joins + identity_rules.reviewed_contacts)
    earlier_donors = set(before.loc[before["identity_status"].eq("confirmed"), "donor_key"])
    rows = [
        *list_joins(before, after, earlier_per_key, reviewed),
        *list_splits(before, after, now_per_key, identity_rules),
        *list_renames(after, earlier_per_key, now_per_key),
        *list_status_changes(before, after, earlier_donors, reviewed),
        *list_held_key_changes(before, after),
        *list_removed_filings(before, after),
        *list_new_places(before, after, earlier_donors, joins),
        *list_changed_cells(before, after),
        *sum_new_filings(before, after),
    ]
    report = pd.DataFrame(rows, columns=REPORT_COLUMNS)
    text_columns = [column for column in REPORT_COLUMNS if column not in ("filings", "money")]
    report[text_columns] = report[text_columns].fillna("")
    report["filings"] = report["filings"].fillna(0).astype(int)
    report["money"] = report["money"].fillna(0.0).round(2)
    return report


def add_status_and_name(cleaned: pd.DataFrame, held_keys: set[str]) -> pd.DataFrame:
    """Add each filing's status, from the hold rows, and name."""
    status = cleaned.get("identity_status")
    if status is None:
        status = cleaned["donor_key"].isin(held_keys).map({True: "held", False: "confirmed"})
    return cleaned.assign(identity_status=status, contributor_name=common.show_names(cleaned))


def _map_keys_of_confirmed(before: pd.DataFrame, after: pd.DataFrame, by: str, other: str) -> pd.Series:
    """Return, per key of one side, the other side's keys."""
    old = before.index.intersection(after.index)
    confirmed = old[
        before.loc[old, "identity_status"].eq("confirmed") & after.loc[old, "identity_status"].eq("confirmed")
    ]
    moves = pd.DataFrame({"before": before.loc[confirmed, "donor_key"], "after": after.loc[confirmed, "donor_key"]})
    return moves.groupby(by)[other].unique().map(sorted)


def _group_reviewed_joins(
    before: pd.DataFrame, after: pd.DataFrame, merges: tuple[tuple[str, str], ...]
) -> dict[str, common.UnionFind]:
    """Credit reviewed anchors only within their actual resulting identity."""
    reviewed = defaultdict(common.UnionFind)
    for a, b in merges:
        if a in before.index and b in before.index and a in after.index and b in after.index:
            key = after.at[a, "donor_key"]
            if key == after.at[b, "donor_key"]:
                reviewed[key].join(before.at[a, "donor_key"], before.at[b, "donor_key"])
    return reviewed


def list_joins(
    before: pd.DataFrame, after: pd.DataFrame, earlier_per_key: pd.Series, reviewed: dict[str, common.UnionFind]
) -> list[dict]:
    """List the keys that join two earlier keys."""
    rows = []
    for after_key, earlier in earlier_per_key[earlier_per_key.map(len).gt(1)].items():
        filings = after[after["donor_key"].eq(after_key)]
        evidence, review = describe_keys(before, earlier), is_reviewed_join(reviewed[after_key], earlier)
        rows.append(
            build_key_row(
                JOINED, filings, after_key, " + ".join(earlier), after_key, evidence=evidence, reviewed=review
            )
        )
    return rows


def describe_keys(df: pd.DataFrame, donor_keys: list[str]) -> str:
    """Write the evidence of each key in turn."""
    return " || ".join(f"{key}: {describe_donor(df[df['donor_key'].eq(key)])}" for key in donor_keys)


def describe_donor(filings: pd.DataFrame) -> str:
    """Write a donor's names, places and employers."""
    names = sorted(set(filings["contributor_name"]))
    places = filings["contributor_city"] + " " + filings["contributor_state"] + " " + filings["contributor_zip"]
    employers = sorted(set(filings["contributor_employer"]) - {""})
    return f"{' / '.join(names)}; {' / '.join(sorted(set(places)))}; {' / '.join(employers) or 'no employer'}"


def build_key_row(kind: str, filings: pd.DataFrame, donor_key: str, before: str, after: str, **cells: str) -> dict:
    """Return the report row of a donor key that changed."""
    return build_report_row(kind, filings, donor_key=donor_key, column="donor_key", before=before, after=after, **cells)


def build_report_row(kind: str, filings: pd.DataFrame, **cells: str) -> dict:
    """Return one report row: count, money and given cells."""
    return {
        "kind": kind,
        "name": filings["contributor_name"].iloc[0],
        "filings": len(filings),
        "money": read_money(filings).sum(),
        **cells,
    }


def read_money(df: pd.DataFrame) -> pd.Series:
    """Return each filing's amount as a number."""
    return pd.to_numeric(df["contribution_receipt_amount"], errors="coerce").fillna(0.0)


def is_reviewed_join(reviewed: common.UnionFind, donor_keys: list[str]) -> str:
    """Say whether a reviewed row joins these keys."""
    return REVIEWED if len({reviewed.find(key) for key in donor_keys}) == 1 else NOT_REVIEWED


def list_splits(
    before: pd.DataFrame, after: pd.DataFrame, now_per_key: pd.Series, identity_rules: keys.IdentityRules
) -> list[dict]:
    """List the earlier keys that split in two."""
    rows = []
    splits = now_per_key[now_per_key.map(len).gt(1)]
    if splits.empty:
        return rows
    earlier = before.groupby("donor_key")
    current = after.groupby("donor_key")
    separated = _reviewed_separations(before, after, identity_rules)
    for before_key, now in splits.items():
        filings = earlier.get_group(before_key)
        sides = {key: current.get_group(key) for key in now}
        evidence = " || ".join(f"{key}: {describe_donor(side)}" for key, side in sides.items())
        review = is_split_reviewed(sides, separated[before_key], identity_rules)
        rows.append(
            build_key_row(SPLIT, filings, before_key, before_key, " + ".join(now), evidence=evidence, reviewed=review)
        )
    return rows


def _reviewed_separations(before: pd.DataFrame, after: pd.DataFrame, identity_rules: keys.IdentityRules) -> dict:
    """Index separated pairs by their original donor key."""
    separated = defaultdict(set)
    for a, b in identity_rules.separate_filings:
        if a in before.index and b in before.index and a in after.index and b in after.index:
            old = before.at[a, "donor_key"]
            if old == before.at[b, "donor_key"]:
                separated[old].add(frozenset((after.at[a, "donor_key"], after.at[b, "donor_key"])))
    return separated


def is_split_reviewed(sides: dict[str, pd.DataFrame], separated: set, identity_rules: keys.IdentityRules) -> str:
    """Check every pair resulting from a split."""
    review = REVIEWED
    for a, b in combinations(sides, 2):
        if frozenset((a, b)) in separated or keys.are_filings_kept_apart(sides[a], sides[b], identity_rules):
            continue
        if proof.share_proof(proof.collect_proof(sides[a]), proof.collect_proof(sides[b])):
            return NOT_REVIEWED
        review = NO_SHARED_PROOF
    return review


def list_renames(after: pd.DataFrame, earlier_per_key: pd.Series, now_per_key: pd.Series) -> list[dict]:
    """List the keys that only took another name."""
    rows = []
    for before_key, now in now_per_key[now_per_key.map(len).eq(1)].items():
        after_key = now[0]
        if after_key != before_key and list(earlier_per_key[after_key]) == [before_key]:
            filings = after[after["donor_key"].eq(after_key)]
            rows.append(
                build_key_row(RENAMED, filings, after_key, before_key, after_key, evidence=describe_donor(filings))
            )
    return rows


def list_held_key_changes(before: pd.DataFrame, after: pd.DataFrame) -> list[dict]:
    """Report changed hold keys separately from confirmed donor splits."""
    old = before.index[before["identity_status"].eq("held")]
    common_ids = old.intersection(after.index[after["identity_status"].eq("held")])
    changed = common_ids[before.loc[common_ids, "donor_key"].ne(after.loc[common_ids, "donor_key"])]
    return [
        build_report_row(
            "held key changed",
            after.loc[[sid]],
            name="",
            donor_key=after.at[sid, "donor_key"],
            column="donor_key",
            before=before.at[sid, "donor_key"],
            after=after.at[sid, "donor_key"],
            evidence=sid,
        )
        for sid in changed
    ]


def list_status_changes(
    before: pd.DataFrame, after: pd.DataFrame, earlier_donors: set[str], reviewed: dict[str, common.UnionFind]
) -> list[dict]:
    """List the filings whose identity status changed."""
    old = before.index.intersection(after.index)
    changed = old[before.loc[old, "identity_status"].ne(after.loc[old, "identity_status"])]
    moves = pd.DataFrame(
        {
            "status": before.loc[changed, "identity_status"] + " to " + after.loc[changed, "identity_status"],
            "before": before.loc[changed, "donor_key"],
            "after": after.loc[changed, "donor_key"],
        }
    )
    rows = []
    for (status, before_key, after_key), group in moves.groupby(["status", "before", "after"]):
        review = ""
        if status == HELD_TO_CONFIRMED and after_key in earlier_donors:
            review = is_reviewed_join(reviewed[after_key], [before_key, after_key])
        cells = {"donor_key": after_key, "column": "identity_status", "before": before_key, "after": after_key}
        evidence = show_sub_ids(group.index)
        rows.append(build_report_row(status, after.loc[group.index], **cells, evidence=evidence, reviewed=review))
    return rows


def show_sub_ids(sub_ids: pd.Index | pd.Series) -> str:
    """Return the first sub_ids a report row shows."""
    return " / ".join(list(sub_ids)[:FILINGS_SHOWN])


def list_removed_filings(before: pd.DataFrame, after: pd.DataFrame) -> list[dict]:
    """List the filings no longer in the file."""
    removed = before.loc[before.index.difference(after.index)]
    return [
        build_report_row(REMOVED, filings, donor_key=key, evidence=show_sub_ids(filings.index))
        for key, filings in removed.groupby("donor_key")
    ]


def list_new_places(
    before: pd.DataFrame, after: pd.DataFrame, earlier_donors: set[str], merges: tuple[tuple[str, str], ...]
) -> list[dict]:
    """List new places of a donor without shared proof."""
    added = after.loc[after.index.difference(before.index)]
    joined = added[common.find_confirmed_people(added) & added["donor_key"].isin(earlier_donors)]
    anchors = {
        new
        for pair in merges
        for new, prior in (pair, pair[::-1])
        if new in joined.index
        and prior in before.index
        and prior in after.index
        and after.at[new, "donor_key"] == after.at[prior, "donor_key"]
    }
    place = ["contributor_name", "contributor_city", "contributor_state"]
    rows = []
    for (key, *where), new_filings in joined.groupby(["donor_key", *place]):
        donor = after[after["donor_key"].eq(key)]
        at_place = donor[place].eq(where).all(axis=1)
        if at_place.sum() > len(new_filings):
            continue
        if proof.share_proof(proof.collect_proof(donor[at_place]), proof.collect_proof(donor[~at_place])):
            continue
        evidence = f"new: {describe_donor(new_filings)} || earlier: {describe_donor(donor[~at_place])}"
        review = REVIEWED if anchors.intersection(new_filings.index) else NOT_REVIEWED
        cells = {"donor_key": key, "column": "sub_id", "after": show_sub_ids(new_filings.index)}
        rows.append(build_report_row(NEW_PLACE, new_filings, **cells, evidence=evidence, reviewed=review))
    return rows


def list_changed_cells(before: pd.DataFrame, after: pd.DataFrame) -> list[dict]:
    """List the old filings whose cells changed."""
    old = before.index.intersection(after.index)
    left_out = ("donor_key", "identity_status", "contributor_name")
    columns = [column for column in before.columns if column in after.columns and column not in left_out]
    amounts = read_money(after.loc[old])
    rows = []
    for column in columns:
        changed = old[before.loc[old, column].ne(after.loc[old, column])]
        cells = after.loc[changed, ["donor_key", "contributor_name"]].assign(
            before=before.loc[changed, column], after=after.loc[changed, column], money=amounts[changed]
        )
        grouped = (
            cells.rename_axis("sub_id").reset_index().groupby(["donor_key", "contributor_name", "before", "after"])
        )
        table = grouped.agg(filings=("sub_id", "size"), money=("money", "sum"), evidence=("sub_id", show_sub_ids))
        table = table.reset_index().rename(columns={"contributor_name": "name"})
        rows += table.assign(kind=OLD_FILING, column=column).to_dict("records")
    return rows


def sum_new_filings(before: pd.DataFrame, after: pd.DataFrame) -> list[dict]:
    """Sum new filings and new donors per committee."""
    added = after.loc[after.index.difference(before.index)]
    known = added["donor_key"].isin(set(before["donor_key"]))
    rows = []
    for kind, filings in ((NEW_FILINGS_OF_EARLIER_DONORS, added[known]), (NEW_DONORS, added[~known])):
        for committee, group in filings.groupby("recipient_committee"):
            rows.append(
                build_report_row(kind, group, name=committee, evidence=f"{group['donor_key'].nunique():,} donors")
            )
    return rows


def summarize(report: pd.DataFrame) -> pd.DataFrame:
    """Count rows, donors, filings and money per kind."""
    return report.groupby(["kind", "column"], sort=False, as_index=False).agg(
        rows=("kind", "size"), donors=("donor_key", "nunique"), filings=("filings", "sum"), money=("money", "sum")
    )


def stop_on_unreviewed(report: pd.DataFrame) -> None:
    """Exit 1 while an identity change has no reviewed row."""
    unreviewed = report[report["reviewed"].eq(NOT_REVIEWED)]
    if unreviewed.empty:
        return
    logger.error("%s donor identity changes have no reviewed row in identity_rules.csv:", len(unreviewed))
    for _, row in unreviewed.iterrows():
        if row["kind"] == JOINED:
            needed = f"merge_keys rows joining a filing of each of {row['before']} (one person), or a separate row"
        elif row["kind"] == HELD_TO_CONFIRMED:
            needed = f"a merge_keys row joining filings of {row['before']} and {row['after']}, or a hold row"
        elif row["kind"] == NEW_PLACE:
            needed = f"a merge_keys row (one person), or a separate row (two people) for {row['after']}"
        else:
            needed = f"a separate row for {row['after']} (two people), or a merge_keys row joining them (one person)"
        logger.error("  %s %s, %s: %s", row["kind"], row["donor_key"], row["name"], needed)
        logger.error("    %s", row["evidence"])
    raise SystemExit(1)
