"""Load the cleaned FEC data into PostgreSQL in one transaction.

Run: python loader.py --reset

Steps, in order (main -> _reload_tables), all in one transaction:
    1. read_load_input (before the database is touched), check_reader_role, verify_extensions
    2. reset_schema, create_schema (schema.sql), load_lookups (occupation categories, committees)
    3. load_donors, load_addresses, load_employers (with their primary office), load_donor_links, load_contributions
    4. load_reference_tables, load_roster_tables
    5. case_stored_text, refresh_donor_profiles, grant_read_access

The roster people the filings do not know are added to the filings as rows without a contribution
(new_donor_rows), so step 3 loads their donors, addresses and jobs too; a roster person who files is that donor,
and adds only an image, committees and a card (step 4). Every row goes in through insert_rows (tables.py).
"""

import argparse
import time
from typing import Any

import pandas as pd
import psycopg2

from fec.cleaning.quality_gates import run_quality_gates
from fec.cleaning.rosters import new_donor_rows, read_rosters
from fec.common.columns import LOADED_COLUMNS, check_input
from fec.common.files import read_pipeline_csv
from fec.common.log import get_logger
from fec.common.settings import CLEANED_CSV, EMPLOYER_LOCATIONS_CSV, get_db_config, load_env
from fec.database.display_names import case_stored_text
from fec.database.offices import check_employer_locations, offices_under_reviewed_names, publishable_offices
from fec.database.schema import (
    check_reader_role,
    create_schema,
    grant_read_access,
    refresh_donor_profiles,
    reset_schema,
    verify_extensions,
)
from fec.database.tables import (
    employer_names,
    load_addresses,
    load_contributions,
    load_donor_links,
    load_donors,
    load_employers,
    load_lookups,
    load_reference_tables,
    load_roster_tables,
)
from fec.rules import Rules, read_rules

logger = get_logger(__name__)


def _require_reset_flag() -> None:
    parser = argparse.ArgumentParser(description="Load FEC data into normalized PostgreSQL")
    parser.add_argument("--reset", action="store_true", help="Drop all objects & reload")
    if not parser.parse_args().reset:
        parser.error("use --reset to reload the database")


def read_load_input(rules: Rules) -> tuple[pd.DataFrame, list[dict]]:
    """Read and check the cleaned filings and the company offices, under the reviewed company names.

    The filings pass the quality gates of clean.py; only the offices of companies in this data are checked.
    """
    if not CLEANED_CSV.exists():
        raise FileNotFoundError(f"{CLEANED_CSV} not found; run the pipeline first")
    df = read_pipeline_csv(CLEANED_CSV)
    check_input("loader.py", df.columns, LOADED_COLUMNS)
    quality = run_quality_gates(df)
    if not quality["passed"]:
        raise ValueError("cleaned data failed quality gates: " + "; ".join(quality["issues"]))
    df["contribution_receipt_amount"] = pd.to_numeric(df["contribution_receipt_amount"])

    locations = pd.read_csv(EMPLOYER_LOCATIONS_CSV, dtype=str, keep_default_na=False)
    locations = offices_under_reviewed_names(locations, rules.work.company_names)
    check_employer_locations(locations[locations["employer_name"].isin(employer_names(df))])
    return df, publishable_offices(locations)


def _reload_tables(cur: Any, df: pd.DataFrame, offices: list[dict], roster_people: pd.DataFrame) -> None:
    logger.info("[1/5] Checking database")
    check_reader_role(cur)
    verify_extensions(cur)

    logger.info("[2/5] Resetting schema and loading lookups")
    reset_schema(cur)
    create_schema(cur)
    committee_ids = load_lookups(cur, df)

    logger.info("[3/5] Loading donors, addresses, employers, employments and contributions")
    donor_ids = load_donors(cur, df)
    companies = set(employer_names(df))
    offices = [office for office in offices if office["employer_name"] in companies]
    address_ids = load_addresses(cur, df, offices)
    load_employers(cur, df, offices, address_ids)
    load_donor_links(cur, df)
    load_contributions(cur, df)

    logger.info("[4/5] Loading reference and roster data")
    load_reference_tables(cur)
    load_roster_tables(cur, roster_people, donor_ids, committee_ids)

    logger.info("[5/5] Casing names, updating views and read access")
    case_stored_text(cur)
    refresh_donor_profiles(cur)
    grant_read_access(cur)


def main() -> None:
    """Entry point: reset and reload the database from the cleaned CSV."""
    total_start = time.perf_counter()
    _require_reset_flag()
    try:
        rules = read_rules()
        df, offices = read_load_input(rules)
    except (FileNotFoundError, ValueError) as error:
        raise SystemExit(f"ERROR: {error}") from error

    load_env()
    conn = psycopg2.connect(**get_db_config())
    logger.info("Reading: %s (%s rows)", CLEANED_CSV.name, f"{len(df):,}")
    logger.info("Database: %s", conn.info.dbname)
    # One transaction from the drop to the grants: `with conn` commits at the end, and rolls back on a failure,
    # which keeps the old database.
    with conn:
        filed_keys = set(df["donor_key"])
        roster_people = read_rosters(filed_keys)
        new_donors = new_donor_rows(roster_people, filed_keys, rules.work)
        _reload_tables(conn.cursor(), pd.concat([df, new_donors], ignore_index=True), offices, roster_people)
    conn.close()

    minutes, seconds = divmod(round(time.perf_counter() - total_start), 60)
    logger.info("Database load committed.")
    logger.info("Input: %s rows | %s donor groups", f"{len(df):,}", f"{df['donor_key'].nunique():,}")
    logger.info("Completed in %dm %02ds.", minutes, seconds)
