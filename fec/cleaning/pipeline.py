"""Clean the raw FEC filings, match donors, check and save the cleaned CSV.

Run: python clean.py

Steps, in the order clean and main run them:
    1. read_pipeline_csv         data/raw/contributions.csv; read_rules reads data/rules once
    2. _read_filings             drop a repeated sub_id; read the dates, the FEC's person flag and the generation
    3. apply_filing_corrections  the reviewed work boxes of single filings, written on the filed cells
    4. read_names                each name and entity type: a reviewed row, else the FEC's code, else the name
    5. clean_addresses           USPS standard form and the reviewed address rules, each filing alone
    6. recipient_committee       committee names; only the cleaned and working columns stay
    7. read_work                 company, occupation, category and work status, from the filing's own two boxes
    8. identify_donors           one donor key per person, joined on proof (fec/matching)
    9. _align_donors             one name, the donor's own company rows, one spelling of each house per donor
   10. resolve_employers         each filing's employer status, and the previous employer of a retired filing
   11. run_quality_gates         then data/output/contributions_cleaned.csv
   12. _save_donor_keys          data/cache/donor_keys.csv, so keys stay stable next month
   13. write_reports             new occupations (of the rosters too), employer spellings, identity proposals
"""

from __future__ import annotations

import os
import time

import numpy as np
import pandas as pd

from fec.cleaning.addresses.donor_addresses import align_donor_addresses
from fec.cleaning.addresses.pipeline import clean_addresses
from fec.cleaning.filing_corrections import apply_filing_corrections, reviewed_categories
from fec.cleaning.names import read_names
from fec.cleaning.quality_gates import run_quality_gates
from fec.cleaning.reports import write_reports
from fec.cleaning.work.company_names import apply_donor_company_rows
from fec.cleaning.work.previous_employer import resolve_employers
from fec.cleaning.work.work_fields import read_work
from fec.common import settings as env
from fec.common.columns import CLEAN_COLUMNS
from fec.common.committees import committee_id_to_name
from fec.common.files import read_pipeline_csv, write_csv_atomic, write_json_atomic
from fec.common.log import get_logger
from fec.common.settings import CLEANED_CSV, DONOR_KEYS_CSV, QUALITY_GATES_JSON, RAW_CSV, REPORTS_DIR
from fec.common.text import stripped_text
from fec.matching.donor_names import name_donors
from fec.matching.name_compare import extract_generational_suffix
from fec.matching.pipeline import identify_donors
from fec.rules import Rules, read_rules

logger = get_logger(__name__)

# Read while cleaning and matching, never written: the FEC's own entity type and the generation of the filed name.
_WORKING_COLUMNS = ("fec_entity_type", "_generational_suffix")
# What only a person has: a committee or an organisation leaves them empty.
_PERSON_COLUMNS = ["contributor_first_name", "contributor_last_name", "contributor_employer", "contributor_occupation"]


def clean(raw: pd.DataFrame, rules: Rules, earlier_keys: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return the matched filings, with the working columns the reports read, and the cleaned output."""
    logger.info("[1/5] Reading names")
    df = _read_filings(raw.copy())
    apply_filing_corrections(df, rules.filing_corrections)
    read_names(df, rules.contributor_names, rules.work.company_names)
    logger.info("[2/5] Cleaning addresses")
    df = clean_addresses(df, rules.address_rules, rules.foreign_filings)
    df["recipient_committee"] = df["committee_id"].map(committee_id_to_name()).fillna(df["committee_id"])
    df = df[[column for column in df.columns if column in CLEAN_COLUMNS or column in _WORKING_COLUMNS]]
    logger.info("[3/5] Reading the work fields")
    read_work(df, rules.work, reviewed_categories(rules.filing_corrections))
    logger.info("[4/5] Matching and aligning donors")
    matched = _align_donors(identify_donors(df, rules.identity, earlier_keys), rules)
    output = resolve_employers(matched.copy(), rules.previous_employers, rules.work)[list(CLEAN_COLUMNS)]
    return matched, output


def _read_filings(df: pd.DataFrame) -> pd.DataFrame:
    df["_generational_suffix"] = df["contributor_name"].map(extract_generational_suffix)
    repeated = int(df["sub_id"].duplicated().sum())
    if repeated:
        logger.warning("WARNING: Dropping %s duplicate sub_ids", f"{repeated:,}")
        df = df.drop_duplicates(subset="sub_id", keep="first").copy()
    # Foreign and unknown states do not invalidate contributions.
    state = df["contributor_state"].astype("string").str.strip().str.upper()
    df["contributor_state"] = state.where(state.fillna("") != "", pd.NA).astype(object)
    df["contribution_receipt_date"] = pd.to_datetime(df["contribution_receipt_date"], errors="coerce")
    # The FEC's own flag, written True or False by pull.py.
    df["is_individual"] = stripped_text(df["is_individual"]).eq("True")
    return df


def _align_donors(df: pd.DataFrame, rules: Rules) -> pd.DataFrame:
    """Give each donor one name, their own company rows and one spelling of each house; no step changes a key."""
    df = df.reset_index(drop=True)
    # A held filing stands alone here.
    held = df["identity_status"].ne("confirmed")
    matched_keys = df.loc[held, "donor_key"].copy()
    df.loc[held, "donor_key"] = matched_keys + "|" + df.loc[held, "sub_id"].astype(str)
    name_donors(df, rules.identity.donor_names)
    apply_donor_company_rows(df, rules.work.company_names)
    align_donor_addresses(df)
    df.loc[df["entity_type"].ne("INDIVIDUAL"), _PERSON_COLUMNS] = np.nan
    df.loc[matched_keys.index, "donor_key"] = matched_keys
    return df


def main() -> pd.DataFrame:
    """Read the raw filings, clean them, run the checks and save the cleaned CSV."""
    start = time.perf_counter()
    env.load_env()
    raw = read_pipeline_csv(RAW_CSV)
    logger.info("Reading: %s (%s rows)", os.path.relpath(RAW_CSV, env.PROJECT_ROOT), f"{len(raw):,}")
    rules = read_rules()
    matched, output = clean(raw, rules, _read_earlier_donor_keys())
    logger.info("[5/5] Checking data and saving")
    quality = run_quality_gates(output)
    write_json_atomic(QUALITY_GATES_JSON, {**quality, "stage": "clean"}, indent=2)
    if not quality["passed"]:
        logger.error("  ABORT - quality gates failed, %s kept as it was:", CLEANED_CSV)
        for issue in quality["issues"]:
            logger.error("    %s", issue)
        raise SystemExit(1)
    write_csv_atomic(output, str(CLEANED_CSV))
    _save_donor_keys(matched)
    write_reports(output, matched, raw, rules)
    donors = output.loc[output["entity_type"].eq("INDIVIDUAL"), "donor_key"].nunique()
    minutes, seconds = divmod(round(time.perf_counter() - start), 60)
    logger.info("Rows: %s | Individual donors: %s", f"{len(output):,}", f"{donors:,}")
    logger.info("Saved: %s", os.path.relpath(CLEANED_CSV, env.PROJECT_ROOT))
    logger.info("Reports: %s", os.path.relpath(REPORTS_DIR, env.PROJECT_ROOT))
    logger.info("Completed in %dm %02ds. Next: python geocode.py", minutes, seconds)
    return output


def _read_earlier_donor_keys() -> dict:
    if not DONOR_KEYS_CSV.exists():
        return {}
    keys = pd.read_csv(DONOR_KEYS_CSV, dtype=str, keep_default_na=False)
    return dict(zip(keys["sub_id"], keys["donor_key"], strict=True))


def _save_donor_keys(matched: pd.DataFrame) -> None:
    # Only a matched filing (an individual who is not held) has a matched key: the next run reads no other.
    keys = matched.loc[matched["_matched_key"].notna(), ["sub_id", "_matched_key"]]
    write_csv_atomic(keys.rename(columns={"_matched_key": "donor_key"}), str(DONOR_KEYS_CSV))
