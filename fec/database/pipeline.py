"""Load the cleaned FEC data into PostgreSQL in one transaction.

Run: python loader.py --reset

Steps, in order (main -> _reload_tables), all in one transaction:
    1. check_reader_role, verify_extensions
    2. reset_schema, create_schema (schema.sql), load_occupation_categories, load_committees
    3. load_donors, load_employers
    4. load_addresses, load_donor_addresses, load_employments, load_contributions, link_employer_offices
    5. load_reference_tables, load_roster_tables
    6. case_stored_text, refresh_donor_profiles, grant_read_access

The people of the rosters are added to the filings as rows without a contribution
(read_roster_people), so steps 3 and 4 load their donors, addresses and jobs too.
Each loader of step 2 to 4 adds the IDs it created to these rows as a new column,
so that the next loader can use them.
"""

import argparse
import time
from typing import Any

import pandas as pd
import psycopg2

from fec.common.log import get_logger
from fec.common.settings import CLEANED_CSV, get_db_config, load_env
from fec.database.display_names import case_stored_text
from fec.database.filing_tables import (
    link_employer_offices,
    load_addresses,
    load_contributions,
    load_donor_addresses,
    load_donors,
    load_employers,
    load_employments,
)
from fec.database.input_checks import read_load_input
from fec.database.reference_tables import (
    committee_ids_by_short_name,
    load_committees,
    load_occupation_categories,
    load_reference_tables,
)
from fec.database.rosters import load_roster_tables, read_roster_people
from fec.database.schema import (
    check_reader_role,
    create_schema,
    grant_read_access,
    refresh_donor_profiles,
    reset_schema,
    verify_extensions,
)
from fec.rules import read_rules

logger = get_logger(__name__)


def _require_reset_flag() -> None:
    parser = argparse.ArgumentParser(description="Load FEC data into normalized PostgreSQL")
    parser.add_argument("--reset", action="store_true", help="Drop all objects & reload")
    if not parser.parse_args().reset:
        parser.error("use --reset to reload the database")


def _reload_tables(cur: Any, df: pd.DataFrame, offices: list[dict]) -> None:
    logger.info("[1/6] Checking database")
    check_reader_role(cur)
    verify_extensions(cur)

    logger.info("[2/6] Resetting schema and loading lookups")
    reset_schema(cur)
    create_schema(cur)
    load_occupation_categories(cur, df)
    load_committees(cur)
    df["committee_id"] = df["recipient_committee"].map(committee_ids_by_short_name(cur)).astype("Int64")

    logger.info("[3/6] Loading donors and employers")
    load_donors(cur, df)
    employer_ids = load_employers(cur, df)
    offices = [office for office in offices if office["employer_name"] in employer_ids]

    logger.info("[4/6] Loading addresses, employments and contributions")
    address_ids = load_addresses(cur, df, offices)
    load_donor_addresses(cur, df)
    load_employments(cur, df)
    load_contributions(cur, df[df["sub_id"].notna()])
    link_employer_offices(cur, offices, employer_ids, address_ids)

    logger.info("[5/6] Loading reference and roster data")
    load_reference_tables(cur)
    load_roster_tables(cur, df[df["roster"].notna()])

    logger.info("[6/6] Casing names, updating views and read access")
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
        roster_people = read_roster_people(df, rules.identity.key_merges, rules.work.categories)
        _reload_tables(conn.cursor(), pd.concat([df, roster_people], ignore_index=True), offices)
    conn.close()

    minutes, seconds = divmod(round(time.perf_counter() - total_start), 60)
    logger.info("Database load committed.")
    logger.info("Input: %s rows | %s donor groups", f"{len(df):,}", f"{df['donor_key'].nunique():,}")
    logger.info("Completed in %dm %02ds.", minutes, seconds)
