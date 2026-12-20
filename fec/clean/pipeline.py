"""Run clean.py: read, clean, match, check, save, report."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass

import pandas as pd

from fec import common, gates, paths, rules
from fec.clean import addresses, names, reports, work
from fec.match import donor_names, keys, phases, proof

logger = common.get_logger(__name__)

_WORKING_COLUMNS = ("contributor_name", "_generational_suffix")


def main() -> None:
    """Clean the raw filings, check them, save and report."""
    start = time.perf_counter()
    common.read_env_file()
    raw = _read_raw_filings()
    with common.stop_on_value_error(logger):
        reviewed_rules = read_rules()
        output, left_apart = clean(raw, reviewed_rules, _read_earlier_donor_keys())
    company_names, proposed_merges = reviewed_rules.work_rules.company_names, reviewed_rules.identity.proposed_merges
    logger.info("[6/6] Checking data and saving")
    _stop_on_failed_gates(output, reviewed_rules.named_filings)
    _save_cleaned_files(output, company_names)
    reports.write_reports(output, left_apart, raw, company_names, proposed_merges)
    donors = output.loc[output["entity_type"].eq("INDIVIDUAL"), "donor_key"].nunique()
    logger.info("Rows: %s | Individual donors: %s", f"{len(output):,}", f"{donors:,}")
    logger.info("Saved: %s", os.path.relpath(paths.CLEANED_FILINGS, paths.PROJECT_ROOT))
    logger.info("Reports: %s", os.path.relpath(paths.REPORTS_DIR, paths.PROJECT_ROOT))
    logger.info("Completed in %s. Next: python geocode.py", common.get_elapsed_text(start))


def _read_raw_filings() -> pd.DataFrame:
    """Read contributions.csv; stop when it is missing."""
    if not paths.RAW_FILINGS.exists():
        logger.error("%s is missing: run python pull.py first.", paths.RAW_FILINGS)
        raise SystemExit(1)
    raw = common.read_pipeline_csv(paths.RAW_FILINGS)
    logger.info("Reading: %s (%s rows)", os.path.relpath(paths.RAW_FILINGS, paths.PROJECT_ROOT), f"{len(raw):,}")
    return raw


@dataclass(frozen=True)
class Rules:
    """Every file of data/rules, as clean.py reads it."""

    identity: keys.IdentityRules  # identity_rules.csv: who a filer is
    name_fixes: names.NameRules  # identity_rules.csv: name_fix rows
    address_fixes: pd.DataFrame  # address_rules.csv: fix rows
    abroad_filings: frozenset[str]  # address_rules.csv: foreign rows
    work_rules: work.WorkRules  # employer_rules.csv and occupations.csv
    filing_corrections: pd.DataFrame  # filing_corrections.csv
    previous_employers: tuple[dict, ...]  # filing_corrections.csv: the rows with a previous_employer
    named_filings: tuple[tuple[str, str], ...]  # every file: each row naming a sub_id


def read_rules() -> Rules:
    """Read every rule file clean.py reads."""
    rows = rules.read_rule_files()
    identity_rows = rows[paths.IDENTITY_RULES.name]
    address_rows = rows[paths.ADDRESS_RULES.name]
    correction_rows = rows[paths.FILING_CORRECTIONS.name]
    company_names = work.build_company_names(rows[paths.EMPLOYER_RULES.name])
    work_rules = work.WorkRules(company_names, work.build_occupations(rows[paths.OCCUPATIONS.name]))
    return Rules(
        identity=keys.build_identity_rules(identity_rows),
        name_fixes=names.build_name_rules(identity_rows),
        address_fixes=addresses.build_address_fixes(common.select_action_rows(address_rows, "fix")),
        abroad_filings=frozenset(row["match_sub_id"] for row in common.select_action_rows(address_rows, "foreign")),
        work_rules=work_rules,
        filing_corrections=rules.build_filing_corrections(correction_rows),
        previous_employers=tuple(row for row in correction_rows if row["previous_employer"]),
        named_filings=rules.find_named_filings(rows),
    )


def clean(raw: pd.DataFrame, reviewed_rules: Rules, earlier_keys: dict) -> tuple[pd.DataFrame, list]:
    """Return the cleaned filings and the left_apart pairs."""
    df = _read_filings(raw.copy(deep=False))
    logger.info("[1/6] Applying the reviewed filing corrections")
    rules.apply_filing_corrections(df, reviewed_rules.filing_corrections)
    logger.info("[2/6] Reading names")
    names.read_names(df, reviewed_rules.name_fixes, reviewed_rules.work_rules.company_names)
    logger.info("[3/6] Cleaning addresses")
    df = addresses.clean_addresses(df, reviewed_rules.address_fixes, reviewed_rules.abroad_filings)
    df = df[[column for column in df.columns if column in common.CLEANED_COLUMNS or column in _WORKING_COLUMNS]]
    logger.info("[4/6] Reading the work fields")
    work.read_work(df, reviewed_rules.work_rules, rules.get_reviewed_categories(reviewed_rules.filing_corrections))
    logger.info("[5/6] Matching and aligning donors")
    df, left_apart = phases.identify_donors(df, reviewed_rules.identity, earlier_keys)
    _align_donors(df, reviewed_rules)
    work.resolve_employers(df, reviewed_rules.previous_employers, reviewed_rules.work_rules)
    return df, left_apart


def _read_filings(df: pd.DataFrame) -> pd.DataFrame:
    """Read the suffix, date and committee name."""
    filed_names = common.fill_text(df["contributor_name"])
    df["_generational_suffix"] = [proof.read_name_parts(name).suffix for name in filed_names]
    df["contribution_receipt_date"] = pd.to_datetime(df["contribution_receipt_date"], errors="coerce")
    df["recipient_committee"] = df["committee_id"].map(common.map_committee_names()).fillna(df["committee_id"])
    return df


def _align_donors(df: pd.DataFrame, reviewed_rules: Rules) -> None:
    """Give each donor one name and one house spelling."""
    held = df["identity_status"].ne("confirmed")
    donors = df["donor_key"].where(~held, df["donor_key"] + "|" + df["sub_id"])
    donor_names.name_donors(df, donors, reviewed_rules.identity.donor_names)
    addresses.align_donor_addresses(df, donors)


def _read_earlier_donor_keys() -> dict:
    """Read the donor key cache, or empty."""
    if not paths.DONOR_KEYS_CACHE.exists():
        return {}
    return common.map_donor_keys(common.read_text_csv(paths.DONOR_KEYS_CACHE))


def _stop_on_failed_gates(output: pd.DataFrame, named_filings: tuple[tuple[str, str], ...]) -> None:
    """Stop before saving when a quality gate fails."""
    issues = gates.run_quality_gates(output) + gates.find_rules_without_a_filing(output, named_filings)
    if not issues:
        return
    logger.error("  ABORT - quality gates failed, %s kept as it was:", paths.CLEANED_FILINGS)
    for issue in issues:
        logger.error("    %s", issue)
    raise SystemExit(1)


def _save_cleaned_files(output: pd.DataFrame, company_names: work.CompanyNames) -> None:
    """Save the filings, the company offices and the key cache."""
    locations = common.read_text_csv(paths.EMPLOYER_LOCATIONS)
    offices = work.clean_employer_offices(locations, company_names, common.get_employer_names(output))
    confirmed = common.find_confirmed_people(output)
    common.write_csv_atomic(output[list(common.CLEANED_COLUMNS)], paths.CLEANED_FILINGS)
    common.write_csv_atomic(offices, paths.CLEANED_OFFICES)
    common.write_csv_atomic(output.loc[confirmed, ["sub_id", "donor_key"]], paths.DONOR_KEYS_CACHE)
