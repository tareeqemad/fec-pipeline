"""Clean the raw FEC filings, match donors, check and save the cleaned CSV.

Run: python clean.py

Steps, in the order main runs them:
    1. read_pipeline_csv            data/raw/contributions.csv; read_rules reads data/rules once
    2. clean_and_match              the filed foreign addresses are kept aside, then put back at the end
       a. clean_records             one record at a time:
          _prepare_records          drop duplicate IDs, read dates and the FEC's person flag
          apply_filing_corrections  the reviewed work boxes of single filings, on the filed cells
          _clean_people             name punctuation, entity types (classify_entities), every person's name
                                    (clean_names), the reviewed names and types
          clean_addresses           USPS form and reviewed address rules (cleaning/addresses)
          recipient_committee       committee names; only the cleaned and working columns stay
          read_work                 business names, then each person's company, occupation, category and work
                                    status, read from the two boxes of the filing alone
       b. identify_donors           one donor key per person (fec/matching)
       c. standardize_donors        one name, the donor's own company rows and one address spelling per donor
    3. resolve_employers            each filing's employer status, the previous employer of each retired filing
    4. _save_if_gates_pass          the quality checks (a known committee among them), then
                                    data/output/contributions_cleaned.csv
    5. _save_donor_keys             data/cache/donor_keys.csv, so keys stay stable next month
    6. the reports of fec/cleaning/reports.py: new occupations (of the rosters too), employer spellings, identity
       proposals
"""

from __future__ import annotations

import os
import time

import pandas as pd

from fec.cleaning.addresses.foreign_addresses import restore_foreign_addresses, snapshot_foreign_addresses
from fec.cleaning.addresses.pipeline import clean_addresses
from fec.cleaning.contributor_names import apply_name_corrections, clean_names, preclean_name_punctuation
from fec.cleaning.entity_types import classify_entities, normalize_business_names
from fec.cleaning.filing_corrections import apply_filing_corrections, reviewed_categories
from fec.cleaning.quality_gates import run_quality_gates
from fec.cleaning.reports import write_employer_spellings, write_identity_proposals, write_new_occupations
from fec.cleaning.rosters import new_donor_rows, read_rosters
from fec.cleaning.work.previous_employer import resolve_employers
from fec.cleaning.work.work_fields import read_work
from fec.common import settings as env
from fec.common.columns import CLEAN_COLUMNS
from fec.common.committees import committee_id_to_name
from fec.common.files import read_pipeline_csv, write_csv_atomic, write_json_atomic
from fec.common.log import get_logger
from fec.common.settings import CLEANED_CSV, DONOR_KEYS_CSV, QUALITY_GATES_JSON, RAW_CSV, REPORTS_DIR
from fec.common.text import stripped_text
from fec.matching.name_compare import extract_generational_suffix
from fec.matching.pipeline import identify_donors, standardize_donors
from fec.rules import Rules, read_rules

logger = get_logger(__name__)

# Read while cleaning and matching, never written: the FEC's own entity type and the generation of the filed name.
_WORKING_COLUMNS = ("fec_entity_type", "_generational_suffix")


def clean_and_match(df: pd.DataFrame, rules: Rules, earlier_keys: dict | None = None) -> pd.DataFrame:
    """Clean records and match donors; foreign addresses end as filed."""
    df = df.copy()
    foreign = snapshot_foreign_addresses(df, rules.foreign_filings)
    df_clean = clean_records(df, rules)
    logger.info("[4/5] Matching and standardizing donors")
    df_clean = identify_donors(df_clean, rules.identity, earlier_keys)
    df_clean = standardize_donors(df_clean, rules)
    restore_foreign_addresses(df_clean, foreign)
    return df_clean


def clean_records(df: pd.DataFrame, rules: Rules) -> pd.DataFrame:
    """Clean names, entity types and addresses, then read the work fields, one record at a time."""
    logger.info("[1/5] Cleaning names")
    df = _prepare_records(df)
    apply_filing_corrections(df, rules.filing_corrections)
    df = _clean_people(df, rules)
    logger.info("[2/5] Cleaning addresses")
    df = clean_addresses(df, rules.address_rules, rules.foreign_filings)
    df["recipient_committee"] = df["committee_id"].map(committee_id_to_name()).fillna(df["committee_id"])
    # The cleaned columns, and the working columns donor matching still reads.
    df = df[[column for column in df.columns if column in CLEAN_COLUMNS or column in _WORKING_COLUMNS]]
    logger.info("[3/5] Reading the work fields")
    normalize_business_names(df, rules.work.company_names)
    read_work(df, rules.work, reviewed_categories(rules.filing_corrections))
    return df


def _prepare_records(df: pd.DataFrame) -> pd.DataFrame:
    df["_generational_suffix"] = df["contributor_name"].map(extract_generational_suffix)
    dup_count = int(df["sub_id"].duplicated().sum())
    if dup_count:
        logger.warning("WARNING: Dropping %s duplicate sub_ids", f"{dup_count:,}")
        df = df.drop_duplicates(subset="sub_id", keep="first").copy()
    # Foreign and unknown states do not invalidate contributions.
    state = df["contributor_state"].astype("string").str.strip().str.upper()
    df["contributor_state"] = state.where(state.fillna("") != "", pd.NA).astype(object)
    dates = pd.to_datetime(df["contribution_receipt_date"], errors="coerce")
    df["contribution_receipt_date"] = dates
    n_future, n_unread = int((dates > pd.Timestamp.now() + pd.Timedelta(days=30)).sum()), int(dates.isna().sum())
    if n_future or n_unread:
        logger.warning("WARNING: future dates (>30 days ahead): %s; unparseable dates: %s", n_future, n_unread)
    # The FEC's own flag, written True or False by pull.py, and its own entity type (empty in the filings pulled
    # before it was saved): classify_entities reads both, then entity_type says who is a person.
    df["is_individual"] = stripped_text(df["is_individual"]).eq("True")
    return df


def _clean_people(df: pd.DataFrame, rules: Rules) -> pd.DataFrame:
    preclean_name_punctuation(df)
    # The type is read from the name and the employer as filed; the work fields are read once the type is known.
    classify_entities(df, rules.work.company_names)
    clean_names(df)
    # A reviewed name can name an organisation (BANK, FIRST CENTRAL is FIRST CENTRAL SAVINGS BANK): its row gives
    # the type too, so it is matched as an organisation, not as a person.
    apply_name_corrections(df, rules.contributor_names)
    return df


def main() -> pd.DataFrame:
    """Read the raw filings, clean them, run the checks and save the cleaned CSV."""
    start = time.perf_counter()
    env.load_env()
    df = read_pipeline_csv(RAW_CSV)
    logger.info("Reading: %s (%s rows)", os.path.relpath(RAW_CSV, env.PROJECT_ROOT), f"{len(df):,}")
    rules = read_rules()
    cleaned = clean_and_match(df, rules, earlier_keys=_read_earlier_donor_keys())
    output = resolve_employers(cleaned.copy(), rules.previous_employers, rules.work)[list(CLEAN_COLUMNS)]
    logger.info("[5/5] Checking data and saving")
    _save_if_gates_pass(output, rules)
    _save_donor_keys(cleaned)
    filed_keys = set(output["donor_key"])
    roster_donors = new_donor_rows(read_rosters(filed_keys), filed_keys, rules.work)
    write_new_occupations(output, roster_donors)
    write_employer_spellings(output, df, rules.work.company_names)
    write_identity_proposals(cleaned, rules.identity.proposed_merges)
    _print_summary(output, time.perf_counter() - start)
    logger.info("Next: python geocode.py")
    return output


def _read_earlier_donor_keys() -> dict:
    if not DONOR_KEYS_CSV.exists():
        return {}
    keys = pd.read_csv(DONOR_KEYS_CSV, dtype=str, keep_default_na=False)
    return dict(zip(keys["sub_id"], keys["donor_key"], strict=True))


def _save_donor_keys(cleaned: pd.DataFrame) -> None:
    # Only a matched filing (an individual who is not held) has a matched key: the next run reads no other.
    keys = cleaned.loc[cleaned["_matched_key"].notna(), ["sub_id", "_matched_key"]]
    write_csv_atomic(keys.rename(columns={"_matched_key": "donor_key"}), str(DONOR_KEYS_CSV))


def _print_summary(df: pd.DataFrame, elapsed: float) -> None:
    donors = df.loc[df["entity_type"].eq("INDIVIDUAL"), "donor_key"].nunique()
    minutes, seconds = divmod(round(elapsed), 60)
    logger.info("Clean checks passed.")
    logger.info("Rows: %s | Individual donors: %s", f"{len(df):,}", f"{donors:,}")
    logger.info("Saved: %s", os.path.relpath(CLEANED_CSV, env.PROJECT_ROOT))
    logger.info("Reports: %s", os.path.relpath(REPORTS_DIR, env.PROJECT_ROOT))
    logger.info("Completed in %dm %02ds.", minutes, seconds)


def _save_if_gates_pass(output: pd.DataFrame, rules: Rules) -> None:
    quality = run_quality_gates(output, rules)
    write_json_atomic(QUALITY_GATES_JSON, {**quality, "stage": "clean"}, indent=2)
    if not quality["passed"]:
        logger.error("  ABORT - quality gates failed, %s kept as it was:", CLEANED_CSV)
        for issue in quality["issues"]:
            logger.error("    %s", issue)
        raise SystemExit(1)
    write_csv_atomic(output, str(CLEANED_CSV))
