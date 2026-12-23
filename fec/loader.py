"""Load the cleaned data into PostgreSQL in one transaction."""

import argparse
import logging
import time
from typing import Any

import pandas as pd
import psycopg2
from psycopg2.extensions import quote_ident

from fec.database import tables
from fec.shared import committee_list, files, filing_columns, gates, paths, runs, word_lists

logger = logging.getLogger(__name__)

REQUIRED_EXTENSIONS = ["pg_trgm", "cube", "earthdistance"]
DATABASE_OWNER = "fec_owner"
DATABASE_READER = "fec_app"

OBJECTS_SQL = """
    SELECT matviewname, 'MATERIALIZED VIEW'
    FROM pg_matviews WHERE schemaname = 'public'
    UNION ALL
    SELECT viewname, 'VIEW' FROM pg_views WHERE schemaname = 'public'
    UNION ALL
    SELECT tablename, 'TABLE' FROM pg_tables WHERE schemaname = 'public'
"""


# Reset and reload the database from the cleaned CSV.
def main() -> None:
    runs.set_up_logging()
    total_start = time.perf_counter()
    _require_reset_flag()
    with runs.stop_on_value_error():
        df, offices, people = read_load_input()
        built = tables.build_tables(df, offices, people)

    runs.read_env_file()
    try:
        connection = psycopg2.connect(**get_db_config())
    except psycopg2.OperationalError as error:
        logger.error("Cannot connect to PostgreSQL: %s", error)
        raise SystemExit(1) from error
    logger.info("Reading: %s (%s rows)", paths.CLEANED_FILINGS.name, f"{len(df):,}")
    logger.info("Database: %s", connection.info.dbname)
    try:
        with connection:
            _reload_tables(connection.cursor(), df, built)
    except (RuntimeError, ValueError, psycopg2.Error) as error:
        logger.error("%s", error)
        raise SystemExit(1) from error
    finally:
        connection.close()

    logger.info("Database load committed.")
    logger.info("Input: %s rows | %s donor groups", f"{len(df):,}", f"{df['donor_key'].nunique():,}")
    logger.info("Completed in %s.", runs.get_elapsed_text(total_start))


# Build PostgreSQL connection settings from the environment.
def get_db_config() -> dict:
    return {
        "host": runs.get_env("PG_HOST", "localhost"),
        "port": int(runs.get_env("PG_PORT", "5432")),
        "dbname": runs.get_env("PG_DBNAME", "fec_db"),
        "user": runs.get_env("PG_USER", required=True),
        "password": runs.get_env("PG_PASSWORD", required=True),
    }


# Stop unless the command was given --reset.
def _require_reset_flag() -> None:
    parser = argparse.ArgumentParser(description="Load FEC data into normalized PostgreSQL")
    parser.add_argument("--reset", action="store_true", help="Drop all objects & reload")
    if not parser.parse_args().reset:
        parser.error("use --reset to reload the database")


# Read and check the cleaned filings, offices and leadership.
def read_load_input() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    for path in (paths.CLEANED_FILINGS, paths.CLEANED_OFFICES, paths.LEADERSHIP):
        if not path.exists():
            raise ValueError(f"{path} not found; run the pipeline first")
    df = files.read_pipeline_csv(paths.CLEANED_FILINGS)
    runs.check_input("loader.py", df.columns, filing_columns.LOADED_COLUMNS)
    issues = gates.run_quality_gates(df)
    if issues:
        raise ValueError("cleaned data failed quality gates: " + "; ".join(issues))
    offices = files.read_text_csv(paths.CLEANED_OFFICES).replace("", None)
    runs.check_input("loader.py", offices.columns, filing_columns.OFFICE_COLUMNS)
    people = files.read_text_csv(paths.LEADERSHIP)
    check_leadership(people)
    return df, offices, people


# Stop on a leadership.csv row that breaks a check.
def check_leadership(people: pd.DataFrame) -> None:
    names = people["first_name"] + " " + people["last_name"]
    leader = people["is_leader"]
    accomplice = people["is_key_accomplice"]
    known = committee_list.read_committee_short_names() | {""}
    checks = (
        ("is_leader is true or false", ~leader.isin(["true", "false"])),
        ("is_key_accomplice is true or false", ~accomplice.isin(["true", "false"])),
        ("each person is a leader or a key accomplice", leader.eq("false") & accomplice.eq("false")),
        ("the committee is empty or one of data/reference/committees.csv", ~people["committee"].isin(known)),
        ("the state is empty or a US state", ~people["state_code"].isin(word_lists.US_STATES | {""})),
    )
    issues = [f"{message}: not for {names[invalid].tolist()}" for message, invalid in checks if invalid.any()]
    if issues:
        raise ValueError("leadership.csv: " + "; ".join(issues))


# Rebuild the schema and load every table.
def _reload_tables(cursor: Any, df: pd.DataFrame, built: dict[str, pd.DataFrame]) -> None:
    logger.info("[1/5] Checking database")
    check_owner_role(cursor)
    check_reader_role(cursor)
    check_extensions(cursor)

    logger.info("[2/5] Resetting schema")
    reset_schema(cursor)
    create_schema(cursor)

    logger.info("[3/5] Loading %s tables", len(built))
    for table, frame in built.items():
        tables.insert_rows(cursor, table, frame)
    tables.set_id_sequences(cursor)

    logger.info("[4/5] Checking totals")
    check_loaded_totals(cursor, df.assign(committee_id=built["contributions"]["committee_id"]))

    logger.info("[5/5] Updating views and read access")
    refresh_donor_profiles(cursor)
    grant_read_access(cursor)


# Require the login that owns the tables.
def check_owner_role(cursor: Any) -> None:
    cursor.execute("SELECT current_user")
    current_user = cursor.fetchone()[0]
    if current_user != DATABASE_OWNER:
        raise RuntimeError(f"Loader must run as {DATABASE_OWNER}, not {current_user}. Set PG_USER={DATABASE_OWNER}.")


# Require a reader login without admin rights or inherited roles.
def check_reader_role(cursor: Any) -> None:
    cursor.execute(
        """
        SELECT
            rolsuper OR rolcreaterole OR rolcreatedb OR rolreplication OR rolbypassrls,
            EXISTS (SELECT 1 FROM pg_auth_members WHERE member = pg_roles.oid)
        FROM pg_roles
        WHERE rolname = %s
        """,
        (DATABASE_READER,),
    )
    role = cursor.fetchone()
    if role is None:
        raise RuntimeError(f"Database role {DATABASE_READER} does not exist")
    if role[0]:
        raise RuntimeError(f"{DATABASE_READER} must be unprivileged")
    if role[1]:
        raise RuntimeError(f"{DATABASE_READER} must not inherit another role")


# Require the extensions the schema uses.
def check_extensions(cursor: Any) -> None:
    cursor.execute("SELECT extname FROM pg_extension")
    present = {row[0] for row in cursor.fetchall()}
    missing = [extension for extension in REQUIRED_EXTENSIONS if extension not in present]
    if missing:
        sql = " ".join(f"CREATE EXTENSION IF NOT EXISTS {extension};" for extension in missing)
        raise RuntimeError(
            f"Missing PostgreSQL extensions: {', '.join(missing)}\n"
            "Run as a PostgreSQL superuser before loader.py --reset:\n"
            f'  sudo -u postgres psql -d {cursor.connection.info.dbname} -c "{sql}"'
        )


# Drop every public table and view.
def reset_schema(cursor: Any) -> None:
    cursor.execute(OBJECTS_SQL)
    for name, kind in cursor.fetchall():
        cursor.execute(f"DROP {kind} IF EXISTS {quote_ident(name, cursor)} CASCADE")


# Run schema.sql on the emptied database.
def create_schema(cursor: Any) -> None:
    cursor.execute(paths.DATABASE_SCHEMA.read_text(encoding="utf-8"))


# Stop unless counts and sums per committee and cycle match.
def check_loaded_totals(cursor: Any, df: pd.DataFrame) -> None:
    cursor.execute(
        "SELECT committee_id, election_cycle, count(*), sum(amount) FROM contributions GROUP BY 1, 2 ORDER BY 1, 2"
    )
    loaded = [(committee, cycle, count, round(float(total), 2)) for committee, cycle, count, total in cursor.fetchall()]
    totals = df.groupby(["committee_id", "two_year_transaction_period"])["contribution_receipt_amount"].agg(
        ["count", "sum"]
    )
    filed = [(*group, count, round(total, 2)) for group, count, total in totals.itertuples(name=None)]
    if loaded != filed:
        raise RuntimeError(f"Loaded totals {loaded} differ from the cleaned file {filed}")


# Update the table statistics and fill the cached donor profiles.
def refresh_donor_profiles(cursor: Any) -> None:
    cursor.execute("ANALYZE")
    cursor.execute("REFRESH MATERIALIZED VIEW mv_donor_profile")
    cursor.execute("ANALYZE mv_donor_profile")


# Give the reader login SELECT on every table.
def grant_read_access(cursor: Any) -> None:
    for statement in (
        "REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM PUBLIC",
        f"REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM {DATABASE_READER}",
        "REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC",
        f"REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM {DATABASE_READER}",
        f"GRANT SELECT ON ALL TABLES IN SCHEMA public TO {DATABASE_READER}",
    ):
        cursor.execute(statement)
