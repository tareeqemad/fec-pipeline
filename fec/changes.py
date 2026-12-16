"""Compare the cleaned file with main and list changes."""

import argparse
import io
import subprocess
import sys
from itertools import combinations
from pathlib import Path

import pandas as pd

from fec.common import (
    CHANGES_CSV,
    CHANGES_SUMMARY_CSV,
    CLEANED_CSV,
    PROJECT_ROOT,
    get_logger,
    read_text_csv,
    write_csv_atomic,
)
from fec.match.keys import IdentityRules, build_identity_rules, filings_kept_apart
from fec.match.phases import UnionFind
from fec.match.proof import proof_of_filings, share_proof
from fec.rules import read_rule_rows

logger = get_logger(__name__)

REPORT_COLUMNS = ["kind", "donor_key", "name", "column", "before", "after", "filings", "money", "evidence", "reviewed"]
NEW_PLACE = "new filing, no shared street, ZIP or employer"


def read_cleaned(source: Path | io.BytesIO) -> pd.DataFrame:
    """Read a cleaned file as text, indexed by sub_id."""
    return read_text_csv(source).set_index("sub_id")


def read_cleaned_from_git(revision: str) -> pd.DataFrame:
    """Read the cleaned file at a git branch or commit."""
    path = CLEANED_CSV.relative_to(PROJECT_ROOT).as_posix()
    shown = subprocess.run(["git", "show", f"{revision}:{path}"], cwd=PROJECT_ROOT, capture_output=True, check=False)
    if shown.returncode != 0:
        logger.error("Cannot read %s at %s: %s", path, revision, shown.stderr.decode().strip())
        raise SystemExit(1)
    return read_cleaned(io.BytesIO(shown.stdout))


def money(df: pd.DataFrame) -> pd.Series:
    """Return each filing's amount as a number."""
    return pd.to_numeric(df["contribution_receipt_amount"], errors="coerce").fillna(0.0)


def report_row(kind: str, filings: pd.DataFrame, **cells: str) -> dict:
    """Return one report row: count, money and given cells."""
    return (
        {"kind": kind, "name": filings["contributor_name"].iloc[0]}
        | cells
        | {
            "filings": len(filings),
            "money": money(filings).sum(),
        }
    )


def describe_donor(filings: pd.DataFrame) -> str:
    """Write a donor's names, places and employers."""
    names = sorted(set(filings["contributor_name"]))
    places = filings["contributor_city"] + " " + filings["contributor_state"] + " " + filings["contributor_zip"].str[:5]
    employers = sorted(set(filings["contributor_employer"]) - {""})
    return f"{' / '.join(names)}; {' / '.join(sorted(set(places)))}; {' / '.join(employers) or 'no employer'}"


def describe_keys(df: pd.DataFrame, keys: list[str]) -> str:
    """Write the evidence of each key in turn."""
    return " || ".join(f"{key}: {describe_donor(df[df['donor_key'].eq(key)])}" for key in keys)


def split_review(after: pd.DataFrame, keys_now: list[str], rules: IdentityRules) -> str:
    """Say whether a split is reviewed."""
    sides = [after[after["donor_key"].eq(key)] for key in keys_now]
    if any(filings_kept_apart(side_a, side_b, rules) for side_a, side_b in combinations(sides, 2)):
        return "yes"
    proofs = [proof_of_filings(side) for side in sides]
    return "no" if any(share_proof(a, b) for a, b in combinations(proofs, 2)) else "no shared proof"


def _reviewed_joins(before: pd.DataFrame, rules: IdentityRules) -> UnionFind:
    """Group the earlier keys a reviewed merge_keys row joins."""
    reviewed = UnionFind()
    for sub_id_a, sub_id_b in rules.merges:
        if sub_id_a in before.index and sub_id_b in before.index:
            reviewed.union(before.at[sub_id_a, "donor_key"], before.at[sub_id_b, "donor_key"])
    return reviewed


def is_reviewed_join(reviewed: UnionFind, keys: list[str]) -> str:
    """Say whether a reviewed row joins these keys."""
    return "yes" if len({reviewed.find(key) for key in keys}) == 1 else "no"


def _keys_of_confirmed(before: pd.DataFrame, after: pd.DataFrame, by: str, other: str) -> pd.Series:
    """Return, per key of one side, the other side's keys."""
    old = before.index.intersection(after.index)
    confirmed = old[
        before.loc[old, "identity_status"].eq("confirmed") & after.loc[old, "identity_status"].eq("confirmed")
    ]
    moves = pd.DataFrame({"before": before.loc[confirmed, "donor_key"], "after": after.loc[confirmed, "donor_key"]})
    return moves.groupby(by)[other].unique().map(sorted)


def joined_rows(before: pd.DataFrame, after: pd.DataFrame, rules: IdentityRules) -> list[dict]:
    """List the keys that join two earlier keys."""
    earlier_per_key = _keys_of_confirmed(before, after, "after", "before")
    reviewed = _reviewed_joins(before, rules)
    rows = []
    for after_key, earlier in earlier_per_key[earlier_per_key.map(len).gt(1)].items():
        filings = after[after["donor_key"].eq(after_key)]
        evidence = describe_keys(before, earlier)
        rows.append(
            report_row("joined", filings, donor_key=after_key, column="donor_key", before=" + ".join(earlier))
            | {"after": after_key, "evidence": evidence, "reviewed": is_reviewed_join(reviewed, earlier)}
        )
    return rows


def split_rows(before: pd.DataFrame, after: pd.DataFrame, rules: IdentityRules) -> list[dict]:
    """List the earlier keys that split in two."""
    now_per_key = _keys_of_confirmed(before, after, "before", "after")
    rows = []
    for before_key, now in now_per_key[now_per_key.map(len).gt(1)].items():
        filings = before[before["donor_key"].eq(before_key)]
        evidence, review = describe_keys(after, now), split_review(after, now, rules)
        rows.append(
            report_row("split", filings, donor_key=before_key, column="donor_key", before=before_key)
            | {"after": " + ".join(now), "evidence": evidence, "reviewed": review}
        )
    return rows


def renamed_rows(before: pd.DataFrame, after: pd.DataFrame) -> list[dict]:
    """List the keys that only took another name."""
    earlier_per_key = _keys_of_confirmed(before, after, "after", "before")
    now_per_key = _keys_of_confirmed(before, after, "before", "after")
    rows = []
    for before_key, now in now_per_key[now_per_key.map(len).eq(1)].items():
        after_key = now[0]
        if after_key != before_key and list(earlier_per_key[after_key]) == [before_key]:
            filings = after[after["donor_key"].eq(after_key)]
            rows.append(
                report_row("renamed", filings, donor_key=after_key, column="donor_key", before=before_key)
                | {"after": after_key, "evidence": describe_donor(filings)}
            )
    return rows


def status_rows(before: pd.DataFrame, after: pd.DataFrame, rules: IdentityRules) -> list[dict]:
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
    earlier_donors = set(before.loc[before["identity_status"].eq("confirmed"), "donor_key"])
    reviewed = _reviewed_joins(before, rules)
    rows = []
    for (status, before_key, after_key), group in moves.groupby(["status", "before", "after"]):
        review = ""
        if status == "held to confirmed" and after_key in earlier_donors:
            review = is_reviewed_join(reviewed, [before_key, after_key])
        rows.append(
            report_row(status, after.loc[group.index], donor_key=after_key, column="identity_status")
            | {"before": before_key, "after": after_key, "evidence": " / ".join(group.index[:10]), "reviewed": review}
        )
    return rows


def removed_rows(before: pd.DataFrame, after: pd.DataFrame) -> list[dict]:
    """List the filings no longer in the file."""
    removed = before.loc[before.index.difference(after.index)]
    return [
        report_row("removed", filings, donor_key=key, evidence=" / ".join(filings.index[:10]))
        for key, filings in removed.groupby("donor_key")
    ]


def new_place_rows(before: pd.DataFrame, after: pd.DataFrame, rules: IdentityRules) -> list[dict]:
    """List new places of a donor without shared proof."""
    earlier_keys = set(before.loc[before["identity_status"].eq("confirmed"), "donor_key"])
    added = after.loc[after.index.difference(before.index)]
    joined = added[
        added["entity_type"].eq("INDIVIDUAL")
        & added["identity_status"].eq("confirmed")
        & added["donor_key"].isin(earlier_keys)
    ]
    anchors = [sub_id for pair in rules.merges for sub_id in pair]
    reviewed_keys = set(after.loc[after.index.intersection(anchors), "donor_key"])
    place = ["contributor_name", "contributor_city", "contributor_state"]
    rows = []
    for (key, *where), new_filings in joined.groupby(["donor_key", *place]):
        donor = after[after["donor_key"].eq(key)]
        at_place = donor[place].eq(where).all(axis=1)
        if at_place.sum() > len(new_filings):
            continue
        if share_proof(proof_of_filings(donor[at_place]), proof_of_filings(donor[~at_place])):
            continue
        evidence = f"new: {describe_donor(new_filings)} || earlier: {describe_donor(donor[~at_place])}"
        rows.append(
            report_row(NEW_PLACE, new_filings, donor_key=key, column="sub_id", after=" / ".join(new_filings.index[:10]))
            | {"evidence": evidence, "reviewed": "yes" if key in reviewed_keys else "no"}
        )
    return rows


def changed_cell_rows(before: pd.DataFrame, after: pd.DataFrame) -> list[dict]:
    """List the old filings whose cells changed."""
    old = before.index.intersection(after.index)
    columns = [column for column in before.columns if column in after.columns]
    columns = [column for column in columns if column not in ("donor_key", "identity_status")]
    amounts = money(after.loc[old])
    cells = []
    for column in columns:
        changed = old[before.loc[old, column].ne(after.loc[old, column])]
        frame = after.loc[changed, ["donor_key", "contributor_name"]].assign(column=column, money=amounts[changed])
        cells.append(frame.assign(before=before.loc[changed, column], after=after.loc[changed, column]))
    cells = pd.concat(cells).rename_axis("sub_id").reset_index()
    cells["column"] = pd.Categorical(cells["column"], categories=columns)
    grouped = cells.groupby(["column", "donor_key", "contributor_name", "before", "after"], observed=True)
    table = grouped.agg(
        filings=("sub_id", "size"), money=("money", "sum"), evidence=("sub_id", lambda ids: " / ".join(ids.iloc[:10]))
    )
    table = table.reset_index().rename(columns={"contributor_name": "name"}).assign(kind="old filing")
    return table.astype({"column": str}).to_dict("records")


def new_filing_rows(before: pd.DataFrame, after: pd.DataFrame) -> list[dict]:
    """Sum new filings and new donors per committee."""
    added = after.loc[after.index.difference(before.index)]
    known = added["donor_key"].isin(set(before["donor_key"]))
    rows = []
    for kind, filings in (("new filings of earlier donors", added[known]), ("new donors", added[~known])):
        for committee, group in filings.groupby("recipient_committee"):
            evidence = f"{group['donor_key'].nunique():,} donors"
            rows.append(report_row(kind, group, evidence=evidence) | {"name": committee})
    return rows


def build_report(before: pd.DataFrame, after: pd.DataFrame, rules: IdentityRules) -> pd.DataFrame:
    """Compare two cleaned files and return the report rows."""
    rows = [
        *joined_rows(before, after, rules),
        *split_rows(before, after, rules),
        *renamed_rows(before, after),
        *status_rows(before, after, rules),
        *removed_rows(before, after),
        *new_place_rows(before, after, rules),
        *changed_cell_rows(before, after),
        *new_filing_rows(before, after),
    ]
    report = pd.DataFrame(rows, columns=REPORT_COLUMNS)
    text_columns = [column for column in REPORT_COLUMNS if column not in ("filings", "money")]
    report[text_columns] = report[text_columns].fillna("")
    report["filings"] = report["filings"].fillna(0).astype(int)
    report["money"] = report["money"].fillna(0.0).round(2)
    return report


def summarize(report: pd.DataFrame) -> pd.DataFrame:
    """Count rows, donors, filings and money per kind."""
    return report.groupby(["kind", "column"], sort=False, as_index=False).agg(
        rows=("kind", "size"), donors=("donor_key", "nunique"), filings=("filings", "sum"), money=("money", "sum")
    )


def stop_on_unreviewed(report: pd.DataFrame) -> None:
    """Exit 1 while an identity change has no reviewed row."""
    unreviewed = report[report["reviewed"].eq("no")]
    if unreviewed.empty:
        return
    logger.error("%s donor identity changes have no reviewed row in identity_rules.csv:", len(unreviewed))
    for _, row in unreviewed.iterrows():
        if row["kind"] == "joined":
            needed = f"merge_keys rows joining a filing of each of {row['before']} (one person), or a separate row"
        elif row["kind"] == "held to confirmed":
            needed = f"a merge_keys row joining filings of {row['before']} and {row['after']}, or a hold row"
        elif row["column"] == "sub_id":
            needed = f"a merge_keys row (one person), or a separate row (two people) for {row['after']}"
        else:
            needed = f"a separate row for {row['after']} (two people), or a merge_keys row joining them (one person)"
        logger.error("  %s %s, %s: %s", row["kind"], row["donor_key"], row["name"], needed)
        logger.error("    %s", row["evidence"])
    raise SystemExit(1)


def _read_arguments() -> argparse.Namespace:
    """Read the command line arguments."""
    parser = argparse.ArgumentParser(description="List what the cleaned file changed since an earlier one")
    parser.add_argument("--base", default="main", help="git branch or commit holding the earlier cleaned file")
    parser.add_argument("--base-file", type=Path, help="an earlier cleaned file on disk, instead of git")
    parser.add_argument("--file", type=Path, default=CLEANED_CSV, help="the cleaned file to compare")
    return parser.parse_args(sys.argv[1:])


def main() -> None:
    """Compare, write both reports, stop on unreviewed changes."""
    arguments = _read_arguments()
    if arguments.base_file:
        before, earlier_name = read_cleaned(arguments.base_file), str(arguments.base_file)
    else:
        before, earlier_name = read_cleaned_from_git(arguments.base), f"{arguments.base} (git)"
    after = read_cleaned(arguments.file)
    rows_after, rows_before = f"{len(after):,}", f"{len(before):,}"
    logger.info("Comparing %s (%s rows) with %s (%s rows)", arguments.file.name, rows_after, earlier_name, rows_before)
    report = build_report(before, after, build_identity_rules(read_rule_rows("identity_rules.csv")))
    waiting = report["reviewed"].eq("no shared proof").sum()
    if waiting:
        logger.info("%s donors kept apart for want of proof wait for the owner (identity_proposals.csv)", waiting)
    summary = summarize(report)
    write_csv_atomic(report, CHANGES_CSV)
    write_csv_atomic(summary, CHANGES_SUMMARY_CSV)
    logger.info("%s", "No change." if summary.empty else summary.to_string(index=False))
    logger.info("Saved: %s, %s", CHANGES_CSV.name, CHANGES_SUMMARY_CSV.name)
    stop_on_unreviewed(report)
