"""Load the cleaned data into PostgreSQL in one transaction."""

import argparse
import re
import time
from typing import Any

import pandas as pd
import psycopg2

from fec import common, paths, rules
from fec.clean import names, organizations, pipeline
from fec.database import display_names, tables
from fec.match import keys

logger = common.get_logger(__name__)

REQUIRED_EXTENSIONS = ["pg_trgm", "cube", "earthdistance"]
DATABASE_OWNER = "fec_owner"
DATABASE_READER = "fec_app"

RESET_SQL = """
    DROP MATERIALIZED VIEW IF EXISTS public.mv_donor_profile;
    DROP VIEW IF EXISTS public.giving, public.v_donor_profile, public.v_donor_current_address,
        public.v_donor_current_employment, public.v_donor_stats, public.v_latest_filing;
    DROP TABLE IF EXISTS public.contributions, public.donor_employments, public.donor_addresses,
        public.employers, public.addresses, public.donors, public.leadership, public.committees,
        public.occupation_categories, public.zip_centroids, public.zcta_county_rel,
        public.zcta_state_rel, public.us_states;
"""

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
    parser.add_argument("--reset", action="store_true", help="Rebuild FEC tables and views")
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
    identity = reviewed_rules.identity
    raw = common.read_text_csv(paths.RAW_FILINGS)
    check_raw_filings(raw, df)
    pending, approved = organizations.resolve(raw, names.organization_overrides(reviewed_rules.contributor_names))
    identity = organizations.with_holds(identity, pending)
    check_organization_holds(df, pending)
    organizations.check_approved(df, approved)
    evidence, _ = pipeline.prepare_identity_input(common.read_pipeline_csv(paths.RAW_FILINGS), reviewed_rules)
    groups = keys.find_held_groups(evidence, identity)
    groups.index = evidence["sub_id"]
    df["joint_unallocated"] = check_hold_membership(df, groups)
    held_keys = set(df.loc[df["identity_status"].eq("held"), "donor_key"])
    keys.check_separated_filings(df, reviewed_rules.identity)
    check_one_name_per_donor(df, held_keys)
    offices = common.read_text_csv(paths.CLEANED_OFFICES).replace("", None)
    common.check_input("loader.py", offices.columns, common.OFFICE_COLUMNS)
    people = common.read_text_csv(paths.LEADERSHIP)
    check_leadership(people)
    return df, offices, people


def check_hold_membership(df: pd.DataFrame, groups: pd.Series) -> pd.Series:
    """Verify each hold against original evidence before loading."""
    expected = df["sub_id"].map(groups)
    if expected.isna().any():
        raise ValueError("Missing receipt evidence")
    held = expected.ne("")
    targets = expected[held].map(keys.build_hold_key)
    if (
        not held.eq(df["identity_status"].eq("held")).all()
        or not df.loc[held, "donor_key"].eq(targets).all()
        or df.loc[~held, "donor_key"].isin(targets).any()
    ):
        raise ValueError("Receipt does not match hold rules")
    joint = expected.str.startswith("JOINT|")
    if not df.loc[joint, "entity_type"].eq("INDIVIDUAL").all() or df["donor_key"].duplicated(keep=False)[joint].any():
        raise ValueError("Joint receipts must stay independent")
    return joint


def check_organization_holds(df: pd.DataFrame, pending: pd.DataFrame) -> None:
    """Verify each uncertain organization stays independently held."""
    expected = pending["sub_id"].map(lambda sid: keys.build_hold_key(f"ORG|{sid}"))
    current = df.set_index("sub_id").loc[pending["sub_id"]]
    if current["donor_key"].tolist() != expected.tolist() or not current["entity_type"].eq("ORGANIZATION").all():
        raise ValueError("An organization awaiting review changed identity")
    if df["donor_key"].isin(expected).sum() != len(expected):
        raise ValueError("Organization hold includes another receipt")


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
    check_loaded_details(cursor, df)
    tables.set_id_sequences(cursor)
    refresh_donor_profiles(cursor)
    check_donor_profiles(cursor)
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
    """Rebuild only known objects in a dedicated public schema."""
    cursor.execute("SET LOCAL search_path = public, pg_temp")
    cursor.execute("SELECT current_user")
    current_user = cursor.fetchone()[0]
    if current_user != DATABASE_OWNER:
        raise RuntimeError(f"Loader must run as {DATABASE_OWNER}, not {current_user}. Set PG_USER={DATABASE_OWNER}.")

    cursor.execute(OBJECTS_SQL)
    objects = cursor.fetchall()
    wrongly_owned = [f"{kind} {name} ({owner})" for name, kind, owner in objects if owner != DATABASE_OWNER]
    if wrongly_owned:
        raise RuntimeError(f"Ownership check failed. Expected {DATABASE_OWNER}: {', '.join(wrongly_owned[:5])}")

    known = set(re.findall(r"public\.(\w+)", RESET_SQL))
    legacy = ("donations", "VIEW", DATABASE_OWNER) in objects
    if legacy:
        known.add("donations")
    unknown = [name for name, _, _ in objects if name not in known]
    if unknown:
        raise RuntimeError(f"Unexpected public objects: {', '.join(unknown[:5])}")
    if legacy:
        _drop_legacy_view(cursor)
    cursor.execute(RESET_SQL)


def _drop_legacy_view(cursor: Any) -> None:
    """Remove only the former filtered giving view during reset."""
    cursor.execute("CREATE TEMP VIEW expected_legacy AS SELECT * FROM public.giving WHERE donation_amount IS NOT NULL")
    cursor.execute("""
        SELECT pg_get_viewdef('public.donations'::regclass) = pg_get_viewdef('pg_temp.expected_legacy'::regclass)
    """)
    if not cursor.fetchone()[0]:
        raise RuntimeError("Unexpected public view: donations")
    cursor.execute("DROP VIEW pg_temp.expected_legacy, public.donations")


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
        df.assign(amount=df["contribution_receipt_amount"].map(common.exact_amount))
        .groupby(["committee_id", "two_year_transaction_period"])["amount"]
        .agg(["count", "sum"])
    )
    filed = [(*group, count, total) for group, count, total in totals.itertuples(name=None)]
    if loaded != filed:
        raise RuntimeError(f"Loaded totals {loaded} differ from the cleaned file {filed}")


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
    amounts = source["contribution_receipt_amount"].map(common.exact_amount)
    different |= amounts.ne(result["contribution_receipt_amount"].map(common.exact_amount))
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
        "contribution_receipt_date",
    ]
    expected = {
        str(sid): (transaction, committee, int(period), common.exact_amount(amount), key, day)
        for sid, transaction, committee, period, amount, key, day in df[columns].itertuples(index=False, name=None)
    }
    cursor.execute("""
        SELECT c.sub_id, c.transaction_id, cm.committee_short, c.election_cycle, c.amount, d.donor_key,
               to_char(c.receipt_date, 'YYYY-MM-DD')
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


def check_loaded_details(cursor: Any, df: pd.DataFrame) -> None:
    """Compare each displayed address and employment to its filing."""
    columns = [
        "sub_id",
        "identity_status",
        "entity_type",
        *common.ADDRESS_COLUMNS,
        *common.POINT_COLUMNS,
        "contributor_employer",
        "contributor_occupation",
        "occupation_category",
        "employer_status",
        "previous_employer",
        "joint_unallocated",
    ]
    details = df[columns].copy()
    for column in (
        *common.ADDRESS_COLUMNS[:3],
        "contributor_employer",
        "contributor_occupation",
        "occupation_category",
        "previous_employer",
    ):
        details[column] = details[column].astype("category").map(display_names.case_name)
    clean = details.astype(object).where(details.notna(), None)
    expected = {str(sid): tuple(row) for sid, *row in clean.itertuples(index=False, name=None)}
    cursor.execute("""
        SELECT g.receipt_id, g.identity_status, g.entity_type, g.street, a.street_2, g.city, g.state, g.zip,
               a.latitude, a.longitude, g.employer, g.occupation, g.occupation_category,
               g.employer_status, g.previous_employer, g.joint_unallocated
        FROM giving g JOIN contributions c ON c.sub_id = g.receipt_id
        JOIN donor_addresses da ON da.donor_address_id = c.donor_address_id
        JOIN addresses a ON a.address_id = da.address_id
    """)
    for sid, *actual in cursor:
        if expected.pop(str(sid), None) != tuple(actual):
            raise RuntimeError(f"Loaded details differ from cleaned sub_id {sid}")
    if expected:
        raise RuntimeError(f"Missing details for sub_id {next(iter(expected))}")


def refresh_donor_profiles(cursor: Any) -> None:
    """Update the table statistics and fill the cached donor profiles."""
    cursor.execute("ANALYZE")
    cursor.execute("REFRESH MATERIALIZED VIEW mv_donor_profile")
    cursor.execute("ANALYZE mv_donor_profile")


def check_donor_profiles(cursor: Any) -> None:
    """Reconcile cached donor profiles against signed receipts before commit."""
    cursor.execute("""
        WITH receipts AS (
            SELECT donor_key, identity_status, entity_type, joint_unallocated,
                   count(*) AS filings, sum(amount) AS dollars
            FROM giving
            GROUP BY donor_key, identity_status, entity_type, joint_unallocated
        ), profiles AS (
            SELECT donor_key, identity_status, entity_type, joint_unallocated,
                   donation_count, total_amount, first_name, last_name,
                   count(*) OVER (PARTITION BY donor_key) AS copies
            FROM mv_donor_profile
        )
        SELECT coalesce(r.donor_key, p.donor_key)
        FROM receipts r FULL JOIN profiles p ON p.donor_key = r.donor_key
        WHERE r.donor_key IS NULL OR p.donor_key IS NULL OR p.copies <> 1
           OR r.filings IS DISTINCT FROM p.donation_count
           OR r.dollars IS DISTINCT FROM p.total_amount
           OR r.identity_status IS DISTINCT FROM p.identity_status
           OR r.entity_type IS DISTINCT FROM p.entity_type
           OR r.joint_unallocated IS DISTINCT FROM p.joint_unallocated
           OR (r.joint_unallocated AND r.filings <> 1)
           OR (r.identity_status = 'held' AND (p.first_name IS NOT NULL OR p.last_name IS NOT NULL))
        LIMIT 1
    """)
    mismatch = cursor.fetchone()
    if mismatch is not None:
        raise RuntimeError(f"Donor profile differs from receipts for key {mismatch[0]}")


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
