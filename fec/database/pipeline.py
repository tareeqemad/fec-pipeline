"""Load the cleaned data into PostgreSQL in one transaction."""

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
    EMPLOYER_OFFICES_CSV,
    LOADED_COLUMNS,
    OFFICE_COLUMNS,
    REFERENCE_DIR,
    SCHEMA_SQL,
    check_input,
    get_db_config,
    get_logger,
    load_env,
    read_committees,
    read_pipeline_csv,
    read_text_csv,
)
from fec.database.tables import (
    load_addresses,
    load_contributions,
    load_donor_links,
    load_donors,
    load_employers,
    load_leadership,
    load_lookups,
    load_reference_tables,
    set_id_sequences,
)
from fec.rules import Rules, read_rules

logger = get_logger(__name__)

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
    """Require the extensions the schema uses."""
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
    """Drop every public table and view the loader owns."""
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
    """Give the reader login SELECT on every table."""
    for statement in (
        "REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM PUBLIC",
        f"REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM {DATABASE_READER}",
        "REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC",
        f"REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM {DATABASE_READER}",
        f"GRANT SELECT ON ALL TABLES IN SCHEMA public TO {DATABASE_READER}",
    ):
        cur.execute(statement)


def check_loaded_totals(cur: Any, df: pd.DataFrame) -> None:
    """Stop unless counts and sums per committee and cycle match."""
    cur.execute(
        "SELECT committee_id, election_cycle, count(*), sum(amount) FROM contributions GROUP BY 1, 2 ORDER BY 1, 2"
    )
    loaded = [(committee, cycle, count, round(float(total), 2)) for committee, cycle, count, total in cur.fetchall()]
    cycles = pd.to_numeric(df["two_year_transaction_period"])
    totals = df.groupby([df["committee_id"], cycles])["contribution_receipt_amount"].agg(["count", "sum"])
    filed = [(*group, count, round(total, 2)) for group, count, total in totals.itertuples(name=None)]
    if loaded != filed:
        raise RuntimeError(f"Loaded totals {loaded} differ from the cleaned file {filed}")


def _require_reset_flag() -> None:
    """Stop unless the command was given --reset."""
    parser = argparse.ArgumentParser(description="Load FEC data into normalized PostgreSQL")
    parser.add_argument("--reset", action="store_true", help="Drop all objects & reload")
    if not parser.parse_args().reset:
        parser.error("use --reset to reload the database")


def _known_committee(people: pd.DataFrame) -> pd.Series:
    """Find rows naming a committee not in committees.csv."""
    known = {committee["committee_short"] for committee in read_committees()} | {""}
    return ~people["committee"].isin(known)


# What must hold in leadership.csv, and the breaking rows.
LEADERSHIP_CHECKS = (
    ("is_leader is true or false", lambda people: ~people["is_leader"].isin(["true", "false"])),
    ("is_key_accomplice is true or false", lambda people: ~people["is_key_accomplice"].isin(["true", "false"])),
    (
        "each person is a leader or a key accomplice",
        lambda people: people["is_leader"].eq("false") & people["is_key_accomplice"].eq("false"),
    ),
    ("the committee is empty or one of data/reference/committees.csv", _known_committee),
)


def check_leadership(people: pd.DataFrame) -> None:
    """Stop on a leadership.csv row that breaks a check."""
    names = people["first_name"] + " " + people["last_name"]
    issues = [
        f"{must_hold}: not for {names[breaking(people)].tolist()}"
        for must_hold, breaking in LEADERSHIP_CHECKS
        if breaking(people).any()
    ]
    if issues:
        raise ValueError("leadership.csv: " + "; ".join(issues))


def read_load_input(rules: Rules) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Read and check the cleaned filings, offices and leadership."""
    for path in (CLEANED_CSV, EMPLOYER_OFFICES_CSV):
        if not path.exists():
            raise FileNotFoundError(f"{path} not found; run the pipeline first")
    df = read_pipeline_csv(CLEANED_CSV)
    check_input("loader.py", df.columns, LOADED_COLUMNS)
    quality = run_quality_gates(df, rules.named_filings)
    if not quality["passed"]:
        raise ValueError("cleaned data failed quality gates: " + "; ".join(quality["issues"]))
    df["contribution_receipt_amount"] = pd.to_numeric(df["contribution_receipt_amount"])
    offices = read_text_csv(EMPLOYER_OFFICES_CSV).replace("", None)
    check_input("loader.py", offices.columns, OFFICE_COLUMNS)
    people = read_text_csv(REFERENCE_DIR / "leadership.csv")
    check_leadership(people)
    return df, offices, people


def _reload_tables(cur: Any, df: pd.DataFrame, offices: pd.DataFrame, people: pd.DataFrame) -> None:
    """Rebuild the schema and load every table."""
    logger.info("[1/5] Checking database")
    check_reader_role(cur)
    verify_extensions(cur)

    logger.info("[2/5] Resetting schema and loading lookups")
    reset_schema(cur)
    create_schema(cur)
    committees = load_lookups(cur, df)

    logger.info("[3/5] Loading donors, addresses, employers, employments and contributions")
    load_donors(cur, df)
    addresses = load_addresses(cur, df, offices)
    load_employers(cur, df, offices, addresses)
    load_donor_links(cur, df)
    load_contributions(cur, df)

    logger.info("[4/5] Loading reference data and leadership")
    load_reference_tables(cur)
    load_leadership(cur, people, committees)

    logger.info("[5/5] Checking totals, updating views and read access")
    check_loaded_totals(cur, df)
    set_id_sequences(cur)
    refresh_donor_profiles(cur)
    grant_read_access(cur)


def main() -> None:
    """Reset and reload the database from the cleaned CSV."""
    total_start = time.perf_counter()
    _require_reset_flag()
    try:
        rules = read_rules()
        df, offices, people = read_load_input(rules)
    except (FileNotFoundError, ValueError) as error:
        logger.error("%s", error)
        raise SystemExit(1) from error

    load_env()
    conn = psycopg2.connect(**get_db_config())
    logger.info("Reading: %s (%s rows)", CLEANED_CSV.name, f"{len(df):,}")
    logger.info("Database: %s", conn.info.dbname)
    try:
        with conn:
            _reload_tables(conn.cursor(), df, offices, people)
    except (RuntimeError, ValueError) as error:
        logger.error("%s", error)
        raise SystemExit(1) from error
    finally:
        conn.close()

    minutes, seconds = divmod(round(time.perf_counter() - total_start), 60)
    logger.info("Database load committed.")
    logger.info("Input: %s rows | %s donor groups", f"{len(df):,}", f"{df['donor_key'].nunique():,}")
    logger.info("Completed in %dm %02ds.", minutes, seconds)
