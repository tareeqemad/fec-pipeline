"""Run clean.py: read, clean, match, check, save, report."""

import logging
import time
from dataclasses import dataclass

import pandas as pd

from fec.cleaning import addresses, companies, names, reports, work
from fec.matching import committees, donor_names, filed_names, joins, keys
from fec.shared import committee_list, files, filing_columns, gates, paths, rules, runs

logger = logging.getLogger(__name__)


# Clean the raw filings, check them, save and report.
def main() -> None:
    runs.set_up_logging()
    start = time.perf_counter()
    with runs.stop_on(ValueError):
        raw = _read_raw_filings()
        reviewed_rules = read_rules()
        _stop_on_issues(rules.find_unmatched_rules(raw, reviewed_rules.named_filings))
        output, left_apart = clean_filings(raw, reviewed_rules, _read_earlier_keys())
        logger.info("[6/6] Checking data and saving")
        company_names = reviewed_rules.work_rules.company_names
        offices = companies.clean_employer_offices(
            files.read_text_csv(paths.EMPLOYER_LOCATIONS), company_names, filing_columns.get_employer_names(output)
        )
        _stop_on_issues(gates.run_quality_gates(output))
    _save_cleaned_files(output, offices)
    reports.write_reports(output, left_apart, raw, company_names, reviewed_rules.identity.proposed_merges)
    donors = output.loc[filing_columns.find_confirmed_people(output), "donor_key"].nunique()
    held = output.loc[output["identity_status"].eq("held"), "donor_key"].nunique()
    logger.info(
        "Rows: %s | Individual donors: %s | Held, owner not proven: %s", f"{len(output):,}", f"{donors:,}", held
    )
    logger.info("Saved: %s", runs.show_path(paths.CLEANED_FILINGS))
    logger.info("Reports: %s", runs.show_path(paths.REPORTS_DIR))
    logger.info("Completed in %s. Next: python geocode.py", runs.get_elapsed_text(start))


# Read contributions.csv; stop when it is missing.
def _read_raw_filings() -> pd.DataFrame:
    runs.check_file(paths.RAW_FILINGS, written_by="pull.py")
    raw = files.read_text_csv(paths.RAW_FILINGS)
    logger.info("Reading: %s (%s rows)", runs.show_path(paths.RAW_FILINGS), f"{len(raw):,}")
    return raw


# Every file of data/rules, as clean.py reads it.
@dataclass(frozen=True)
class _Rules:
    # identity_rules.csv: who a filer is
    identity: keys.IdentityRules
    committees: committees.CommitteeRules
    # identity_rules.csv: the name_fix rows
    name_fixes: names.NameRules
    # address_rules.csv: the fix rows
    address_fixes: list[dict]
    # address_rules.csv: the filings of the foreign rows
    abroad_filings: frozenset[str]
    # employer_rules.csv and occupations.csv
    work_rules: work.WorkRules
    # filing_corrections.csv
    filing_corrections: pd.DataFrame
    # filing_corrections.csv: the rows with a previous_employer
    previous_employers: tuple[dict, ...]
    # every file: where a row names a sub_id
    named_filings: tuple[tuple[str, str], ...]


# Read every rule file clean.py reads.
def read_rules() -> _Rules:
    rows = rules.read_rule_files()
    identity_rows = rows[paths.IDENTITY_RULES.name]
    address_rows = rows[paths.ADDRESS_RULES.name]
    correction_rows = rows[paths.FILING_CORRECTIONS.name]
    company_names = companies.build_company_names(rows[paths.EMPLOYER_RULES.name])
    work_rules = work.WorkRules(company_names, work.build_occupations(rows[paths.OCCUPATIONS.name]))
    return _Rules(
        identity=keys.build_identity_rules(identity_rows),
        committees=committees.read_committees(rows[paths.COMMITTEE_RULES.name]),
        name_fixes=names.build_name_rules(identity_rows),
        address_fixes=addresses.build_address_fixes(rules.select_action_rows(address_rows, "fix")),
        abroad_filings=frozenset(row["match_sub_id"] for row in rules.select_action_rows(address_rows, "foreign")),
        work_rules=work_rules,
        filing_corrections=work.build_filing_corrections(correction_rows),
        previous_employers=tuple(row for row in correction_rows if row["previous_employer"]),
        named_filings=rules.find_named_filings(rows),
    )


# Return the cleaned filings and the left_apart pairs.
def clean_filings(
    raw: pd.DataFrame, reviewed_rules: _Rules, earlier_keys: dict[str, str]
) -> tuple[pd.DataFrame, list[tuple[str, str, str, str]]]:
    df = _read_filings(raw.copy())
    logger.info("[1/6] Applying the reviewed filing corrections")
    work.apply_filing_corrections(df, reviewed_rules.filing_corrections)
    logger.info("[2/6] Reading names")
    names.read_names(df, reviewed_rules.name_fixes, reviewed_rules.work_rules.company_names)
    committees.resolve_committees(df, reviewed_rules.committees)
    logger.info("[3/6] Cleaning addresses")
    addresses.clean_addresses(df, reviewed_rules.address_fixes, reviewed_rules.abroad_filings)
    logger.info("[4/6] Reading the work fields")
    work.read_work(df, reviewed_rules.work_rules, work.get_reviewed_categories(reviewed_rules.filing_corrections))
    logger.info("[5/6] Matching and aligning donors")
    df, left_apart = joins.identify_donors(df, reviewed_rules.identity, earlier_keys)
    _align_donors(df, reviewed_rules)
    work.resolve_employers(df, reviewed_rules.previous_employers, reviewed_rules.work_rules)
    return df, left_apart


# Read the suffix, amount, date and recipient.
def _read_filings(df: pd.DataFrame) -> pd.DataFrame:
    df["_generational_suffix"] = df["contributor_name"].map(filed_names.read_generation_suffix)
    df["contribution_receipt_amount"] = pd.to_numeric(df["contribution_receipt_amount"], errors="coerce")
    df["contribution_receipt_date"] = pd.to_datetime(df["contribution_receipt_date"], errors="coerce")
    df["recipient_committee"] = df["committee_id"].replace(committee_list.map_committee_names())
    return df


# Give each donor one name and one house spelling.
def _align_donors(df: pd.DataFrame, reviewed_rules: _Rules) -> None:
    held = df["identity_status"].ne("confirmed")
    donors = df["donor_key"].where(~held, df["donor_key"] + "|" + df["sub_id"])
    donor_names.name_donors(df, donors, reviewed_rules.identity.donor_names)
    donor_names.name_hold_groups(df)
    addresses.align_donor_addresses(df, donors)


# Read the donor key cache, or empty.
def _read_earlier_keys() -> dict[str, str]:
    if not paths.DONOR_KEYS_CACHE.exists():
        return {}
    return filing_columns.map_donor_keys(files.read_text_csv(paths.DONOR_KEYS_CACHE))


# Stop before saving when a check fails.
def _stop_on_issues(issues: list[str]) -> None:
    if issues:
        raise ValueError(f"{runs.show_path(paths.CLEANED_FILINGS)} is kept as it was:\n  " + "\n  ".join(issues))


# Save the filings, the company offices and the key cache.
def _save_cleaned_files(output: pd.DataFrame, offices: pd.DataFrame) -> None:
    confirmed = filing_columns.find_confirmed_people(output)
    files.write_csv_atomic(paths.CLEANED_FILINGS, output[list(filing_columns.CLEANED_COLUMNS)])
    files.write_csv_atomic(paths.CLEANED_OFFICES, offices)
    files.write_csv_atomic(paths.DONOR_KEYS_CACHE, output.loc[confirmed, ["sub_id", "donor_key"]])
