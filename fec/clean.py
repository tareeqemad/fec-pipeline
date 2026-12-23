"""Run clean.py: read, clean, match, check, save, report."""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass

import pandas as pd

from fec.cleaning import addresses, companies, names, reports, work
from fec.matching import donor_names, filed_names, joins, keys
from fec.shared import committee_list, files, filing_columns, gates, paths, receipts, rules, runs, text_tools

logger = logging.getLogger(__name__)


# Clean the raw filings, check them, save and report.
def main() -> None:
    runs.set_up_logging()
    start = time.perf_counter()
    raw = _read_raw_filings()
    with runs.stop_on_value_error():
        reviewed_rules = read_rules()
        _stop_on_issues(rules.find_unmatched_rules(raw, reviewed_rules.named_filings))
        output, left_apart = clean_filings(raw, reviewed_rules, _read_earlier_keys())
    company_names, proposed_merges = reviewed_rules.work_rules.company_names, reviewed_rules.identity.proposed_merges
    logger.info("[6/6] Checking data and saving")
    _stop_on_issues(gates.run_quality_gates(output))
    _save_cleaned_files(output, company_names)
    reports.write_reports(output, left_apart, raw, company_names, proposed_merges)
    donors = output.loc[output["entity_type"].eq("INDIVIDUAL"), "donor_key"].nunique()
    logger.info("Rows: %s | Individual donors: %s", f"{len(output):,}", f"{donors:,}")
    logger.info("Saved: %s", os.path.relpath(paths.CLEANED_FILINGS, paths.PROJECT_ROOT))
    logger.info("Reports: %s", os.path.relpath(paths.REPORTS_DIR, paths.PROJECT_ROOT))
    logger.info("Completed in %s. Next: python geocode.py", runs.get_elapsed_text(start))


# Read contributions.csv; stop when it is missing.
def _read_raw_filings() -> pd.DataFrame:
    if not paths.RAW_FILINGS.exists():
        logger.error("%s is missing: run python pull.py first.", paths.RAW_FILINGS)
        raise SystemExit(1)
    raw = files.read_pipeline_csv(paths.RAW_FILINGS)
    logger.info("Reading: %s (%s rows)", os.path.relpath(paths.RAW_FILINGS, paths.PROJECT_ROOT), f"{len(raw):,}")
    return raw


# Every file of data/rules, as clean.py reads it.
@dataclass(frozen=True)
class Rules:
    identity: keys.IdentityRules  # identity_rules.csv: who a filer is
    name_fixes: names.NameRules  # identity_rules.csv: name_fix rows
    address_fixes: list[dict]  # address_rules.csv: fix rows
    abroad_filings: frozenset[str]  # address_rules.csv: foreign rows
    work_rules: work.WorkRules  # employer_rules.csv and occupations.csv
    filing_corrections: pd.DataFrame  # filing_corrections.csv
    previous_employers: tuple[dict, ...]  # filing_corrections.csv: the rows with a previous_employer
    named_filings: tuple[tuple[str, str], ...]  # every file: each row naming a sub_id


# Read every rule file clean.py reads.
def read_rules() -> Rules:
    rows = rules.read_rule_files()
    identity_rows = rows[paths.IDENTITY_RULES.name]
    address_rows = rows[paths.ADDRESS_RULES.name]
    correction_rows = rows[paths.FILING_CORRECTIONS.name]
    company_names = companies.build_company_names(rows[paths.EMPLOYER_RULES.name])
    work_rules = work.WorkRules(company_names, work.build_occupations(rows[paths.OCCUPATIONS.name]))
    return Rules(
        identity=keys.build_identity_rules(identity_rows),
        name_fixes=names.build_name_rules(identity_rows),
        address_fixes=addresses.build_address_fixes(rules.select_action_rows(address_rows, "fix")),
        abroad_filings=frozenset(row["match_sub_id"] for row in rules.select_action_rows(address_rows, "foreign")),
        work_rules=work_rules,
        filing_corrections=work.build_filing_corrections(correction_rows),
        previous_employers=tuple(row for row in correction_rows if row["previous_employer"]),
        named_filings=rules.find_named_filings(rows),
    )


# Return the cleaned filings and the left_apart pairs.
def clean_filings(raw: pd.DataFrame, reviewed_rules: Rules, earlier_keys: dict) -> tuple[pd.DataFrame, list]:
    df = _read_filings(select_contributions(raw))
    logger.info("[1/6] Applying the reviewed filing corrections")
    work.apply_filing_corrections(df, reviewed_rules.filing_corrections)
    logger.info("[2/6] Reading names")
    names.read_names(df, reviewed_rules.name_fixes, reviewed_rules.work_rules.company_names)
    logger.info("[3/6] Cleaning addresses")
    addresses.clean_addresses(df, reviewed_rules.address_fixes, reviewed_rules.abroad_filings)
    logger.info("[4/6] Reading the work fields")
    work.read_work(df, reviewed_rules.work_rules, work.get_reviewed_categories(reviewed_rules.filing_corrections))
    logger.info("[5/6] Matching and aligning donors")
    df, left_apart = joins.identify_donors(df, reviewed_rules.identity, earlier_keys)
    _align_donors(df, reviewed_rules)
    work.resolve_employers(df, reviewed_rules.previous_employers, reviewed_rules.work_rules)
    return df, left_apart


# Keep the contributions; log what the other receipts are.
def select_contributions(raw: pd.DataFrame) -> pd.DataFrame:
    kinds = receipts.name_kinds(raw)
    left_out = raw[kinds.ne(receipts.CONTRIBUTION)]
    totals = left_out.groupby(["committee_id", kinds.rename("kind")])["contribution_receipt_amount"].agg(
        ["size", "sum"]
    )
    for (committee_id, kind), count, money in totals.itertuples(name=None):
        logger.info(
            "Not a contribution, left out: %s %s: %s filings, $%s", committee_id, kind, f"{count:,}", f"{money:,.2f}"
        )
    return raw[kinds.eq(receipts.CONTRIBUTION)].reset_index(drop=True)


# Read the suffix, date, committee name and earmark.
def _read_filings(df: pd.DataFrame) -> pd.DataFrame:
    contributor_names = text_tools.fill_text(df["contributor_name"])
    df["_generational_suffix"] = [filed_names.read_generation_suffix(name) for name in contributor_names]
    df["contribution_receipt_date"] = pd.to_datetime(df["contribution_receipt_date"], errors="coerce")
    df["recipient_committee"] = df["committee_id"].map(committee_list.map_committee_names()).fillna(df["committee_id"])
    earmarks = [receipts.read_earmark(text)[0] for text in text_tools.fill_text(df["fec_receipt_text"])]
    df["earmarked_committee_id"] = pd.Series(earmarks, index=df.index, dtype="string").replace("", pd.NA)
    return df


# Give each donor one name and one house spelling.
def _align_donors(df: pd.DataFrame, reviewed_rules: Rules) -> None:
    held = df["identity_status"].ne("confirmed")
    donors = df["donor_key"].where(~held, df["donor_key"] + "|" + df["sub_id"])
    donor_names.name_donors(df, donors, reviewed_rules.identity.donor_names)
    donor_names.name_hold_groups(df)
    addresses.align_donor_addresses(df, donors)


# Read the donor key cache, or empty.
def _read_earlier_keys() -> dict:
    if not paths.DONOR_KEYS_CACHE.exists():
        return {}
    return filing_columns.map_donor_keys(files.read_text_csv(paths.DONOR_KEYS_CACHE))


# Stop before saving when a check fails.
def _stop_on_issues(issues: list[str]) -> None:
    if not issues:
        return
    logger.error("  ABORT - quality gates failed, %s kept as it was:", paths.CLEANED_FILINGS)
    for issue in issues:
        logger.error("    %s", issue)
    raise SystemExit(1)


# Save the filings, the company offices and the key cache.
def _save_cleaned_files(output: pd.DataFrame, company_names: companies.CompanyNames) -> None:
    locations = files.read_text_csv(paths.EMPLOYER_LOCATIONS)
    named_companies = filing_columns.get_employer_names(output)
    confirmed = filing_columns.find_confirmed_people(output)
    files.write_csv_atomic(output[list(filing_columns.CLEANED_COLUMNS)], paths.CLEANED_FILINGS)
    files.write_csv_atomic(
        companies.clean_employer_offices(locations, company_names, named_companies), paths.CLEANED_OFFICES
    )
    files.write_csv_atomic(output.loc[confirmed, ["sub_id", "donor_key"]], paths.DONOR_KEYS_CACHE)
