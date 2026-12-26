"""Load the cleaned data into PostgreSQL in one transaction."""

import argparse
import logging
import time
from decimal import Decimal
from typing import Any

import pandas as pd
import psycopg2
from psycopg2.extensions import quote_ident

from fec.database import tables
from fec.shared import committee_list, files, filing_columns, gates, paths, runs, word_lists

logger = logging.getLogger(__name__)

_REQUIRED_EXTENSIONS = ["pg_trgm", "cube", "earthdistance"]
_DATABASE_OWNER = "fec_owner"
_DATABASE_READER = "fec_app"

_OBJECTS_SQL = """
    SELECT matviewname, 'MATERIALIZED VIEW'
    FROM pg_matviews WHERE schemaname = 'public'
    UNION ALL
    SELECT viewname, 'VIEW' FROM pg_views WHERE schemaname = 'public'
    UNION ALL
    SELECT tablename, 'TABLE' FROM pg_tables WHERE schemaname = 'public'
"""

# Where the database holds each cleaned column of a filing.
LOADED_VALUES = {
    "sub_id": "c.sub_id::text",
    "transaction_id": "c.transaction_id",
    "donor_key": "d.donor_key",
    "recipient_committee": "cm.committee_short",
    "two_year_transaction_period": "c.election_cycle::text",
    "contribution_receipt_date": "c.receipt_date::text",
    "contribution_receipt_amount": "c.amount",
    "earmarked_committee_id": "c.earmarked_committee_id",
    "contributor_street_1": "upper(a.street_1)",
    "contributor_street_2": "upper(a.street_2)",
    "contributor_city": "upper(a.city)",
    "contributor_state": "a.state_code",
    "contributor_zip": "a.zip_code",
    "contributor_employer": "upper(e.name)",
    "contributor_occupation": "upper(de.occupation)",
}
# Another donor's address or job does not join.
_LOADED_FILINGS_SQL = f"""
    SELECT {", ".join(LOADED_VALUES.values())}
    FROM contributions c
    JOIN donors d ON d.donor_id = c.donor_id
    JOIN committees cm ON cm.committee_id = c.committee_id
    JOIN donor_addresses da ON da.donor_address_id = c.donor_address_id AND da.donor_id = c.donor_id
    JOIN addresses a ON a.address_id = da.address_id
    LEFT JOIN donor_employments de ON de.donor_employment_id = c.donor_employment_id AND de.donor_id = c.donor_id
    LEFT JOIN employers e ON e.employer_id = de.employer_id
"""


# Reset and reload the database from the cleaned CSV.
def main() -> None:
    runs.set_up_logging()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reset", action="store_true", required=True, help="drop every table and view, then load")
    parser.parse_args()
    start = time.perf_counter()
    runs.read_env_file()
    with runs.stop_on(ValueError, RuntimeError, psycopg2.Error):
        df, offices, people = _read_load_input()
        logger.info("Reading: %s (%s rows)", runs.show_path(paths.CLEANED_FILINGS), f"{len(df):,}")
        built = tables.build_tables(df, offices, people)
        connection = _open_connection()
        logger.info("Database: %s", connection.info.dbname)
        try:
            with connection:
                _reload_tables(connection.cursor(), built, df)
        finally:
            connection.close()
    logger.info("Loaded: %s filings | %s donors", f"{len(df):,}", f"{len(built['donors']):,}")
    logger.info("Completed in %s", runs.get_elapsed_text(start))


# Connect to PostgreSQL with the settings of .env.
def _open_connection() -> psycopg2.extensions.connection:
    return psycopg2.connect(
        host=runs.get_env("PG_HOST", "localhost"),
        port=runs.get_env("PG_PORT", "5432"),
        dbname=runs.get_env("PG_DBNAME", "fec_db"),
        user=runs.get_env("PG_USER", required=True),
        password=runs.get_env("PG_PASSWORD", required=True),
    )


# Read and check the cleaned filings, offices and leadership.
def _read_load_input() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    runs.check_file(paths.CLEANED_FILINGS, written_by="clean.py")
    runs.check_file(paths.CLEANED_OFFICES, written_by="clean.py")
    df = files.read_text_csv(paths.CLEANED_FILINGS)
    runs.check_columns(paths.CLEANED_FILINGS, df.columns, filing_columns.LOADED_COLUMNS)
    issues = gates.run_quality_gates(df)
    if issues:
        raise ValueError(f"{runs.show_path(paths.CLEANED_FILINGS)} is not loaded:\n  " + "\n  ".join(issues))
    offices = files.read_text_csv(paths.CLEANED_OFFICES)
    runs.check_columns(paths.CLEANED_OFFICES, offices.columns, filing_columns.OFFICE_COLUMNS)
    people = files.read_text_csv(paths.LEADERSHIP)
    _check_leadership(people)
    return df, offices, people


# Stop on a leadership.csv row that breaks a check.
def _check_leadership(people: pd.DataFrame) -> None:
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
        raise ValueError(f"{paths.LEADERSHIP.name} breaks a check:\n  " + "\n  ".join(issues))


# Rebuild the schema and load every table.
def _reload_tables(cursor: Any, built: dict[str, pd.DataFrame], df: pd.DataFrame) -> None:
    logger.info("[1/5] Checking database")
    _check_owner_role(cursor)
    _check_reader_role(cursor)
    _check_extensions(cursor)

    logger.info("[2/5] Resetting schema")
    _reset_schema(cursor)
    _create_schema(cursor)

    logger.info("[3/5] Loading %s tables", len(built))
    for table, frame in built.items():
        tables.insert_rows(cursor, table, frame)
    tables.set_id_sequences(cursor)

    logger.info("[4/5] Checking every filing")
    check_loaded_filings(cursor, df)

    logger.info("[5/5] Updating views and read access")
    _refresh_donor_profiles(cursor)
    _grant_read_access(cursor)


# Require the login that owns the tables.
def _check_owner_role(cursor: Any) -> None:
    cursor.execute("SELECT current_user")
    current_user = cursor.fetchone()[0]
    if current_user != _DATABASE_OWNER:
        raise RuntimeError(f"Loader must run as {_DATABASE_OWNER}, not {current_user}. Set PG_USER={_DATABASE_OWNER}.")


# Require a reader login without admin rights or inherited roles.
def _check_reader_role(cursor: Any) -> None:
    cursor.execute(
        """
        SELECT
            rolsuper OR rolcreaterole OR rolcreatedb OR rolreplication OR rolbypassrls,
            EXISTS (SELECT 1 FROM pg_auth_members WHERE member = pg_roles.oid)
        FROM pg_roles
        WHERE rolname = %s
        """,
        (_DATABASE_READER,),
    )
    role = cursor.fetchone()
    if role is None:
        raise RuntimeError(f"Database role {_DATABASE_READER} does not exist")
    if role[0]:
        raise RuntimeError(f"{_DATABASE_READER} must be unprivileged")
    if role[1]:
        raise RuntimeError(f"{_DATABASE_READER} must not inherit another role")


# Require the extensions the schema uses.
def _check_extensions(cursor: Any) -> None:
    cursor.execute("SELECT extname FROM pg_extension")
    present = {row[0] for row in cursor.fetchall()}
    missing = [extension for extension in _REQUIRED_EXTENSIONS if extension not in present]
    if missing:
        sql = " ".join(f"CREATE EXTENSION IF NOT EXISTS {extension};" for extension in missing)
        raise RuntimeError(
            f"Missing PostgreSQL extensions: {', '.join(missing)}\n"
            "Run as a PostgreSQL superuser before loader.py --reset:\n"
            f'  sudo -u postgres psql -d {cursor.connection.info.dbname} -c "{sql}"'
        )


# Drop every public table and view.
def _reset_schema(cursor: Any) -> None:
    cursor.execute(_OBJECTS_SQL)
    for name, kind in cursor.fetchall():
        cursor.execute(f"DROP {kind} IF EXISTS {quote_ident(name, cursor)} CASCADE")


# Run schema.sql on the emptied database.
def _create_schema(cursor: Any) -> None:
    cursor.execute(paths.DATABASE_SCHEMA.read_text(encoding="utf-8"))


# Stop unless every filing reads back as it was cleaned.
def check_loaded_filings(cursor: Any, df: pd.DataFrame) -> None:
    cursor.execute(_LOADED_FILINGS_SQL)
    loaded = {row[0]: row for row in cursor.fetchall()}
    cleaned = df[list(LOADED_VALUES)].astype(object)
    cleaned["contribution_receipt_amount"] = cleaned["contribution_receipt_amount"].map(Decimal)
    filings = cleaned.where(cleaned.ne(""), None).itertuples(index=False, name=None)
    wrong = [filing[0] for filing in filings if loaded.get(filing[0]) != filing]
    if wrong or len(loaded) != len(df):
        raise RuntimeError(f"{len(wrong)} filings are not loaded as the cleaned file has them: {', '.join(wrong[:5])}")


# Update the table statistics and fill the cached donor profiles.
def _refresh_donor_profiles(cursor: Any) -> None:
    cursor.execute("ANALYZE")
    cursor.execute("REFRESH MATERIALIZED VIEW mv_donor_profile")
    cursor.execute("ANALYZE mv_donor_profile")


# Give the reader login SELECT on every table.
def _grant_read_access(cursor: Any) -> None:
    for statement in (
        "REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM PUBLIC",
        f"REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM {_DATABASE_READER}",
        "REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC",
        f"REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM {_DATABASE_READER}",
        f"GRANT SELECT ON ALL TABLES IN SCHEMA public TO {_DATABASE_READER}",
    ):
        cursor.execute(statement)
