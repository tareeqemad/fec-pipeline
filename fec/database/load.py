"""Load the cleaned data into PostgreSQL in one transaction."""

import argparse
import time
from decimal import Decimal, InvalidOperation
from typing import Any

import pandas as pd
import psycopg2
from psycopg2.extensions import quote_ident

from fec import common, paths, rules
from fec.clean import pipeline
from fec.database import tables
from fec.match import keys

logger = common.get_logger(__name__)

REQUIRED_EXTENSIONS = ["pg_trgm", "cube", "earthdistance"]
DATABASE_OWNER = "fec_owner"
DATABASE_READER = "fec_app"

OBJECTS_SQL = """
    SELECT matviewname, 'MATERIALIZED VIEW', matviewowner
    FROM pg_matviews WHERE schemaname = 'public'
    UNION ALL
    SELECT viewname, 'VIEW', viewowner FROM pg_views WHERE schemaname = 'public'
    UNION ALL
    SELECT tablename, 'TABLE', tableowner FROM pg_tables WHERE schemaname = 'public'
"""


def main() -> None:
    """Reset and reload the database from the cleaned CSV."""
    total_start = time.perf_counter()
    _require_reset_flag()
    try:
        df, offices, people = read_load_input(rules.read_rules())
    except (FileNotFoundError, ValueError) as error:
        logger.error("%s", error)
        raise SystemExit(1) from error

    common.load_env()
    try:
        connection = psycopg2.connect(**get_db_config())
    except psycopg2.OperationalError as error:
        logger.error("Cannot connect to PostgreSQL: %s", error)
        raise SystemExit(1) from error
    logger.info("Reading: %s (%s rows)", paths.CLEANED_FILINGS.name, f"{len(df):,}")
    logger.info("Database: %s", connection.info.dbname)
    try:
        with connection:
            _reload_tables(connection.cursor(), df, offices, people)
    except (RuntimeError, ValueError) as error:
        logger.error("%s", error)
        raise SystemExit(1) from error
    finally:
        connection.close()

    minutes, seconds = divmod(round(time.perf_counter() - total_start), 60)
    logger.info("Database load committed.")
    logger.info("Input: %s rows | %s donor groups", f"{len(df):,}", f"{df['donor_key'].nunique():,}")
    logger.info("Completed in %dm %02ds.", minutes, seconds)


def get_db_config() -> dict:
    """Build PostgreSQL connection settings from the environment."""
    return {
        "host": common.get_env("PG_HOST", "localhost"),
        "port": int(common.get_env("PG_PORT", "5432")),
        "dbname": common.get_env("PG_DBNAME", "fec_db"),
        "user": common.get_env("PG_USER", required=True),
        "password": common.get_env("PG_PASSWORD", required=True),
    }


def _require_reset_flag() -> None:
    """Stop unless the command was given --reset."""
    parser = argparse.ArgumentParser(description="Load FEC data into normalized PostgreSQL")
    parser.add_argument("--reset", action="store_true", help="Drop all objects & reload")
    if not parser.parse_args().reset:
        parser.error("use --reset to reload the database")


def read_load_input(reviewed_rules: rules.Rules) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Read and check the cleaned filings, offices and leadership."""
    for path in (paths.CLEANED_FILINGS, paths.CLEANED_OFFICES):
        if not path.exists():
            raise FileNotFoundError(f"{path} not found; run the pipeline first")
    df = common.read_pipeline_csv(paths.CLEANED_FILINGS)
    common.check_input("loader.py", df.columns, common.LOADED_COLUMNS)
    issues = pipeline.run_quality_gates(df, reviewed_rules.named_filings)
    if issues:
        raise ValueError("cleaned data failed quality gates: " + "; ".join(issues))
    held_keys = keys.find_held_keys(reviewed_rules.identity)
    expected_status = df["donor_key"].isin(held_keys).map({True: "held", False: "confirmed"})
    if not df["identity_status"].eq(expected_status).fillna(False).all():
        raise ValueError("Identity status does not match hold rules")
    check_one_name_per_donor(df, held_keys)
    if paths.RAW_FILINGS.exists():
        check_raw_filings(common.read_text_csv(paths.RAW_FILINGS), df)
    offices = common.read_text_csv(paths.CLEANED_OFFICES).replace("", None)
    common.check_input("loader.py", offices.columns, common.OFFICE_COLUMNS)
    people = common.read_text_csv(paths.LEADERSHIP)
    check_leadership(people)
    return df, offices, people


def check_one_name_per_donor(df: pd.DataFrame, held_keys: set[str]) -> None:
    """Stop on a donor shown under two names."""
    shown = df[["donor_key", "contributor_first_name", "contributor_last_name"]].drop_duplicates()
    two = sorted(set(shown.loc[shown["donor_key"].duplicated() & ~shown["donor_key"].isin(held_keys), "donor_key"]))
    if two:
        raise ValueError(f"{len(two)} donors are shown under two names, the first {', '.join(two[:5])}")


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


def _reload_tables(cursor: Any, df: pd.DataFrame, offices: pd.DataFrame, people: pd.DataFrame) -> None:
    """Rebuild the schema and load every table."""
    logger.info("[1/5] Checking database")
    check_reader_role(cursor)
    verify_extensions(cursor)

    logger.info("[2/5] Resetting schema and loading lookups")
    reset_schema(cursor)
    create_schema(cursor)
    committees = tables.load_lookups(cursor, df)

    logger.info("[3/5] Loading donors, addresses, employers, employments and contributions")
    tables.load_donors(cursor, df)
    addresses = tables.load_addresses(cursor, df, offices)
    tables.load_employers(cursor, df, offices, addresses)
    tables.load_donor_links(cursor, df)
    tables.load_contributions(cursor, df)

    logger.info("[4/5] Loading reference data and leadership")
    tables.load_reference_tables(cursor)
    tables.load_leadership(cursor, people, committees)

    logger.info("[5/5] Checking totals, updating views and read access")
    check_loaded_totals(cursor, df)
    check_loaded_filings(cursor, df)
    tables.set_id_sequences(cursor)
    refresh_donor_profiles(cursor)
    grant_read_access(cursor)


def check_reader_role(cursor: Any) -> None:
    """Require a reader login without admin rights or inherited roles."""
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


def verify_extensions(cursor: Any) -> None:
    """Require the extensions the schema uses."""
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


def reset_schema(cursor: Any) -> None:
    """Drop every public table and view the loader owns."""
    cursor.execute("SELECT current_user")
    current_user = cursor.fetchone()[0]
    if current_user != DATABASE_OWNER:
        raise RuntimeError(f"Loader must run as {DATABASE_OWNER}, not {current_user}. Set PG_USER={DATABASE_OWNER}.")

    cursor.execute(OBJECTS_SQL)
    objects = cursor.fetchall()
    wrongly_owned = [f"{kind} {name} ({owner})" for name, kind, owner in objects if owner != DATABASE_OWNER]
    if wrongly_owned:
        raise RuntimeError(f"Ownership check failed. Expected {DATABASE_OWNER}: {', '.join(wrongly_owned[:5])}")

    for name, kind, _ in objects:
        cursor.execute(f"DROP {kind} IF EXISTS {quote_ident(name, cursor)} CASCADE")


def create_schema(cursor: Any) -> None:
    """Run schema.sql on the emptied database."""
    cursor.execute(paths.DATABASE_SCHEMA.read_text(encoding="utf-8"))


def check_loaded_totals(cursor: Any, df: pd.DataFrame) -> None:
    """Stop unless counts and sums per committee and cycle match."""
    cursor.execute(
        "SELECT committee_id, election_cycle, count(*), sum(amount) FROM contributions GROUP BY 1, 2 ORDER BY 1, 2"
    )
    loaded = cursor.fetchall()
    totals = (
        df.assign(amount=df["contribution_receipt_amount"].map(exact_amount))
        .groupby(["committee_id", "two_year_transaction_period"])["amount"]
        .agg(["count", "sum"])
    )
    filed = [(*group, count, total) for group, count, total in totals.itertuples(name=None)]
    if loaded != filed:
        raise RuntimeError(f"Loaded totals {loaded} differ from the cleaned file {filed}")


def exact_amount(value: object) -> Decimal:
    """Keep the signed amount, rejecting fractions of cents."""
    try:
        amount = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError(f"Invalid amount: {value}") from error
    if not amount.is_finite() or amount != amount.quantize(Decimal("0.01")):
        raise ValueError(f"Invalid amount: {value}")
    return amount


def check_raw_filings(raw: pd.DataFrame, cleaned: pd.DataFrame) -> None:
    """Check transaction facts against the original text amounts."""
    source = raw.set_index("sub_id")
    result = cleaned.set_index("sub_id")
    if not source.index.is_unique or not result.index.is_unique:
        raise ValueError("Duplicate sub_ids")
    if not source.index.sort_values().equals(result.index.sort_values()):
        raise ValueError("Raw and cleaned sub_ids differ")
    result = result.loc[source.index]
    different = source["transaction_id"].ne(result["transaction_id"])
    different |= source["committee_id"].map(common.map_committee_names()).ne(result["recipient_committee"])
    different |= source["two_year_transaction_period"].ne(result["two_year_transaction_period"].astype(str))
    different |= source["contribution_receipt_date"].ne(result["contribution_receipt_date"])
    amounts = source["contribution_receipt_amount"].map(exact_amount)
    different |= amounts.ne(result["contribution_receipt_amount"].map(exact_amount))
    if different.any():
        raise ValueError(f"Cleaned transaction differs from raw sub_id {source.index[different][0]}")


def check_loaded_filings(cursor: Any, df: pd.DataFrame) -> None:
    """Match every loaded transaction to its cleaned source."""
    columns = [
        "sub_id",
        "transaction_id",
        "recipient_committee",
        "two_year_transaction_period",
        "contribution_receipt_amount",
        "donor_key",
    ]
    expected = {
        str(sid): (transaction, committee, int(period), exact_amount(amount), key)
        for sid, transaction, committee, period, amount, key in df[columns].itertuples(index=False, name=None)
    }
    cursor.execute("""
        SELECT c.sub_id, c.transaction_id, cm.committee_short, c.election_cycle, c.amount, d.donor_key
        FROM contributions c JOIN committees cm USING (committee_id) JOIN donors d USING (donor_id)
        JOIN donor_addresses a ON a.donor_address_id = c.donor_address_id AND a.donor_id = c.donor_id
        LEFT JOIN donor_employments e ON e.donor_employment_id = c.donor_employment_id
        WHERE (e.donor_id = c.donor_id AND d.entity_type = 'INDIVIDUAL')
           OR (c.donor_employment_id IS NULL AND d.entity_type <> 'INDIVIDUAL')
    """)
    for sid, *actual in cursor.fetchall():
        if expected.pop(str(sid), None) != tuple(actual):
            raise RuntimeError(f"Loaded filing differs from cleaned sub_id {sid}")
    if expected:
        raise RuntimeError(f"Missing loaded sub_id {next(iter(expected))}")


def refresh_donor_profiles(cursor: Any) -> None:
    """Update the table statistics and fill the cached donor profiles."""
    cursor.execute("ANALYZE")
    cursor.execute("REFRESH MATERIALIZED VIEW mv_donor_profile")
    cursor.execute("ANALYZE mv_donor_profile")


def grant_read_access(cursor: Any) -> None:
    """Give the reader login SELECT on every table."""
    for statement in (
        "REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM PUBLIC",
        f"REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM {DATABASE_READER}",
        "REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC",
        f"REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM {DATABASE_READER}",
        f"GRANT SELECT ON ALL TABLES IN SCHEMA public TO {DATABASE_READER}",
    ):
        cursor.execute(statement)


def _find_unknown_committees(people: pd.DataFrame) -> pd.Series:
    """Find rows naming a committee not in committees.csv."""
    known = {committee["committee_short"] for committee in common.read_committees()} | {""}
    return ~people["committee"].isin(known)


# What must hold in leadership.csv, and the breaking rows.
LEADERSHIP_CHECKS = (
    ("is_leader is true or false", lambda people: ~people["is_leader"].isin(["true", "false"])),
    ("is_key_accomplice is true or false", lambda people: ~people["is_key_accomplice"].isin(["true", "false"])),
    (
        "each person is a leader or a key accomplice",
        lambda people: people["is_leader"].eq("false") & people["is_key_accomplice"].eq("false"),
    ),
    ("the committee is empty or one of data/reference/committees.csv", _find_unknown_committees),
)
