"""List what the cleaned file changed since the one on main, and stop on an identity change no row reviews.

Run: python changes.py                       the cleaned file against the one on the branch main
     python changes.py --base origin/main    against another git branch or commit
     python changes.py --base-file PATH      against a cleaned file on disk

Steps, in order (main):
    1. read_cleaned           data/output/contributions_cleaned.csv, and the earlier one from git or a file
    2. old_filing_keys        the donor key before and after of every old filing confirmed in both
    3. join_rows, split_rows  earlier keys now one donor, an earlier key now two; with the evidence of each side
                              and whether a merge_keys or separate row of donor_identity_rules.csv reviews it;
                              a split whose keys share no street, ZIP5 or employer waits for the owner
    4. rename_rows            an earlier key whose filings all moved to one new key
    5. status_change_rows     old filings held now, or confirmed now; a held filing joining an earlier donor
    6. removed_rows           filings no longer in the file, per earlier donor
    7. unanchored_new_filing_rows   new filings joined to an earlier donor with no shared street, ZIP5 or employer
    8. changed_value_rows     old filings showing another value, one row per donor, column and change
    9. new_filing_rows        per committee: new filings of earlier donors, and new donors
   10. write_csv_atomic       data/reports/changes.csv and data/reports/changes_summary.csv
   11. stop_on_unreviewed     exit 1 while a row of steps 3, 4, 5 or 7 says reviewed "no"

The two files are compared as text, so the same two files always give the same report. A file compared with
itself gives empty reports and exits 0.
"""

import argparse
import io
import subprocess
import sys
from pathlib import Path

import pandas as pd

from fec.changes.compare import (
    changed_value_rows,
    join_rows,
    new_filing_rows,
    old_filing_keys,
    removed_rows,
    rename_rows,
    split_rows,
    status_change_rows,
    unanchored_new_filing_rows,
)
from fec.common.files import write_csv_atomic
from fec.common.log import get_logger
from fec.common.settings import CHANGES_CSV, CHANGES_SUMMARY_CSV, CLEANED_CSV, PROJECT_ROOT
from fec.matching.identity_rules import IdentityRules, read_identity_rules

logger = get_logger(__name__)

REPORT_COLUMNS = ["kind", "donor_key", "name", "column", "before", "after", "filings", "money", "evidence", "reviewed"]


def read_cleaned(source: Path | io.BytesIO) -> pd.DataFrame:
    """Read a cleaned file as text, indexed by sub_id."""
    return pd.read_csv(source, dtype=str, keep_default_na=False).set_index("sub_id")


def read_cleaned_from_git(revision: str) -> pd.DataFrame:
    """Read the cleaned file as git holds it at a branch or commit."""
    path = CLEANED_CSV.relative_to(PROJECT_ROOT).as_posix()
    shown = subprocess.run(["git", "show", f"{revision}:{path}"], cwd=PROJECT_ROOT, capture_output=True, check=False)
    if shown.returncode != 0:
        logger.error("Cannot read %s at %s: %s", path, revision, shown.stderr.decode().strip())
        raise SystemExit(1)
    return read_cleaned(io.BytesIO(shown.stdout))


def build_report(before: pd.DataFrame, after: pd.DataFrame, identity_rules: IdentityRules) -> pd.DataFrame:
    """Compare two cleaned files and return the rows of changes.csv, identity changes first.

    identity_rules are the reviewed rows that may join or split earlier donors (read_identity_rules).
    """
    keys = old_filing_keys(before, after)
    rows = [
        *join_rows(before, after, keys, identity_rules.key_merges),
        *split_rows(before, after, keys, identity_rules),
        *rename_rows(before, after, keys, identity_rules),
        *status_change_rows(before, after, identity_rules.key_merges),
        *removed_rows(before, after),
        *unanchored_new_filing_rows(before, after, identity_rules),
        *changed_value_rows(before, after),
        *new_filing_rows(before, after),
    ]
    report = pd.DataFrame(rows, columns=REPORT_COLUMNS)
    text_columns = [column for column in REPORT_COLUMNS if column not in ("filings", "money")]
    report[text_columns] = report[text_columns].fillna("")
    report["filings"] = report["filings"].fillna(0).astype(int)
    report["money"] = report["money"].fillna(0.0).round(2)
    return report


def summarize(report: pd.DataFrame) -> pd.DataFrame:
    """Count rows, donors, filings and money per kind and column, in the order of the report."""
    return report.groupby(["kind", "column"], sort=False, as_index=False).agg(
        rows=("kind", "size"), donors=("donor_key", "nunique"), filings=("filings", "sum"), money=("money", "sum")
    )


def stop_on_unreviewed(report: pd.DataFrame) -> None:
    """Exit 1, naming the rows to write, while an identity change has no reviewed row."""
    unreviewed = report[report["reviewed"].eq("no")]
    if unreviewed.empty:
        return
    logger.error("%s donor identity changes have no reviewed row in donor_identity_rules.csv:", len(unreviewed))
    for _, row in unreviewed.iterrows():
        if row["kind"] == "joined":
            needed = f"merge_keys rows joining {row['before']} (one person), or a separate row (two people)"
        elif row["kind"] == "renamed":
            needed = f"the rows naming {row['before']} written with {row['after']}"
        elif row["kind"] == "held to confirmed":
            needed = f"a merge_keys row joining {row['before']} and {row['after']} (one person), or a hold row"
        elif row["column"] == "sub_id":
            needed = f"a merge_keys or merge_names row (one person), or a separate row (two people) for {row['after']}"
        else:
            needed = f"a separate row for {row['after']} (two people), or a merge_keys row joining them (one person)"
        logger.error("  %s %s, %s: %s", row["kind"], row["donor_key"], row["name"], needed)
        logger.error("    %s", row["evidence"])
    raise SystemExit(1)


def _read_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="List what the cleaned file changed since an earlier one")
    parser.add_argument("--base", default="main", help="git branch or commit holding the earlier cleaned file")
    parser.add_argument("--base-file", type=Path, help="an earlier cleaned file on disk, instead of git")
    parser.add_argument("--file", type=Path, default=CLEANED_CSV, help="the cleaned file to compare")
    return parser.parse_args(sys.argv[1:])


def main() -> None:
    """Compare the cleaned file with the earlier one, write the two reports and stop on unreviewed changes."""
    arguments = _read_arguments()
    if arguments.base_file:
        before, earlier_name = read_cleaned(arguments.base_file), str(arguments.base_file)
    else:
        before, earlier_name = read_cleaned_from_git(arguments.base), f"{arguments.base} (git)"
    after = read_cleaned(arguments.file)
    logger.info(
        "Comparing %s (%s rows) with %s (%s rows)",
        arguments.file.name,
        f"{len(after):,}",
        earlier_name,
        f"{len(before):,}",
    )
    report = build_report(before, after, read_identity_rules())
    waiting = report["reviewed"].eq("no shared proof").sum()
    if waiting:
        logger.info("%s donors kept apart for want of proof wait for the owner (identity_proposals.csv)", waiting)
    summary = summarize(report)
    write_csv_atomic(report, CHANGES_CSV)
    write_csv_atomic(summary, CHANGES_SUMMARY_CSV)
    if summary.empty:
        logger.info("No change.")
    else:
        logger.info("%s", summary.to_string(index=False))
    logger.info("Saved: %s, %s", CHANGES_CSV.name, CHANGES_SUMMARY_CSV.name)
    stop_on_unreviewed(report)
