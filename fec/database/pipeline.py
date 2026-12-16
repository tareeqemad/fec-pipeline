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
from psycopg2.extensions import quote_ident

from fec.clean.pipeline import run_quality_gates
from fec.common import (
    CLEANED_CSV,
    DATABASE_OWNER,
    DATABASE_READER,
    EMPLOYER_LOCATIONS_CSV,
    LOADED_COLUMNS,
    SCHEMA_SQL,
    check_input,
    get_db_config,
    get_logger,
    load_env,
    read_pipeline_csv,
)
from fec.database.display_names import case_stored_text
from fec.database.rosters import new_donor_rows, read_rosters
from fec.database.tables import (
    check_employer_locations,
    employer_names,
    load_addresses,
    load_contributions,
    load_donor_links,
    load_donors,
    load_employers,
    load_lookups,
    load_reference_tables,
    load_roster_tables,
    offices_under_reviewed_names,
    publishable_offices,
)
from fec.rules import Rules, read_rules

logger = get_logger(__name__)

# pg_trgm for name search; cube and earthdistance for map radius queries.
REQUIRED_EXTENSIONS = ["pg_trgm", "cube", "earthdistance"]

OBJECTS_SQL = """
    SELECT matviewname, 'MATERIALIZED VIEW', matviewowner
    FROM pg_matviews WHERE schemaname = 'public'
    UNION ALL
    SELECT viewname, 'VIEW', viewowner FROM pg_views WHERE schemaname = 'public'
    UNION ALL
    SELECT tablename, 'TABLE', tableowner FROM pg_tables WHERE schemaname = 'public'
"""


def check_reader_role(cur: Any) -> None:
    """Require a reader login without admin rights or inherited roles."""
    cur.execute(
        """
        SELECT
            rolsuper OR rolcreaterole OR rolcreatedb OR rolreplication OR rolbypassrls,
            EXISTS (SELECT 1 FROM pg_auth_members WHERE member = pg_roles.oid)
        FROM pg_roles
        WHERE rolname = %s
        """,
        (DATABASE_READER,),
    )
    role = cur.fetchone()
    if role is None:
        raise RuntimeError(f"Database role {DATABASE_READER} does not exist")
    if role[0]:
        raise RuntimeError(f"{DATABASE_READER} must be unprivileged")
    if role[1]:
        raise RuntimeError(f"{DATABASE_READER} must not inherit another role")


def verify_extensions(cur: Any) -> None:
    """Require the extensions the schema uses; only a superuser can add them."""
    cur.execute("SELECT extname FROM pg_extension")
    present = {row[0] for row in cur.fetchall()}
    missing = [extension for extension in REQUIRED_EXTENSIONS if extension not in present]
    if missing:
        sql = " ".join(f"CREATE EXTENSION IF NOT EXISTS {extension};" for extension in missing)
        raise RuntimeError(
            f"Missing PostgreSQL extensions: {', '.join(missing)}\n"
            "Run as a PostgreSQL superuser before loader.py --reset:\n"
            f'  sudo -u postgres psql -d {cur.connection.info.dbname} -c "{sql}"'
        )


def reset_schema(cur: Any) -> None:
    """Drop every public table and view, after checking the loader owns them all."""
    cur.execute("SELECT current_user")
    current_user = cur.fetchone()[0]
    if current_user != DATABASE_OWNER:
        raise RuntimeError(f"Loader must run as {DATABASE_OWNER}, not {current_user}. Set PG_USER={DATABASE_OWNER}.")

    cur.execute(OBJECTS_SQL)
    objects = cur.fetchall()
    wrongly_owned = [f"{kind} {name} ({owner})" for name, kind, owner in objects if owner != DATABASE_OWNER]
    if wrongly_owned:
        raise RuntimeError(f"Ownership check failed. Expected {DATABASE_OWNER}: {', '.join(wrongly_owned[:5])}")

    for name, kind, _ in objects:
        cur.execute(f"DROP {kind} IF EXISTS {quote_ident(name, cur)} CASCADE")


def create_schema(cur: Any) -> None:
    """Run schema.sql on the emptied database."""
    cur.execute(SCHEMA_SQL.read_text(encoding="utf-8"))


def refresh_donor_profiles(cur: Any) -> None:
    """Update the table statistics and fill the cached donor profiles."""
    cur.execute("ANALYZE")
    cur.execute("REFRESH MATERIALIZED VIEW mv_donor_profile")
    cur.execute("ANALYZE mv_donor_profile")


def grant_read_access(cur: Any) -> None:
    """Leave the reader login with SELECT on every table and view, and nothing else."""
    for statement in (
        "REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM PUBLIC",
        f"REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM {DATABASE_READER}",
        "REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC",
        f"REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM {DATABASE_READER}",
        f"GRANT SELECT ON ALL TABLES IN SCHEMA public TO {DATABASE_READER}",
    ):
        cur.execute(statement)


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
