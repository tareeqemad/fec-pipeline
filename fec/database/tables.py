"""Fill the database tables, each row through insert_rows."""

from typing import Any

import pandas as pd
from psycopg2.extras import execute_values

from fec.common import ADDRESS_COLUMNS, REFERENCE_DIR, employer_names, read_committees
from fec.database.display_names import CASED_COLUMNS, cased_name

ROWS_PER_STATEMENT = 5000

ADDRESS_TABLE_COLUMNS = ["street_1", "street_2", "city", "state_code", "zip_code"]

EMPLOYMENT_COLUMNS = {
    "donor_id": "donor_id",
    "employer_id": "employer_id",
    "contributor_occupation": "occupation",
    "employer_status": "employer_status",
    "previous_employer_id": "previous_employer_id",
    "occupation_category_id": "occupation_category_id",
}

# Each table is loaded from <table>.csv with these columns.
REFERENCE_TABLES = {
    "us_states": ["state_fips", "code", "name"],
    "zip_centroids": ["zip", "lat", "lng", "source"],
    "zcta_county_rel": ["zcta5", "county_fips", "county_name"],
}


def to_rows(frame: pd.DataFrame) -> list[tuple]:
    """Return the frame's rows as tuples, None for missing."""
    return list(frame.astype(object).where(frame.notna(), None).itertuples(index=False, name=None))


def numbered(frame: pd.DataFrame, key: list[str], id_column: str) -> pd.DataFrame:
    """Sort rows by their natural key; number them from one."""
    rows = frame.sort_values(key, kind="stable").reset_index(drop=True)
    rows.insert(0, id_column, rows.index + 1)
    return rows


def ids_of(keys: pd.DataFrame, table: pd.DataFrame) -> pd.array:
    """Match keys to the table's rows; return its last column."""
    columns = list(range(keys.shape[1]))
    table_keys = table.set_axis([*columns, "id"], axis=1).astype(dict.fromkeys(columns, object))
    found = keys.set_axis(columns, axis=1).astype(object).merge(table_keys, how="left")
    return pd.array(found["id"], dtype="Int64")


def insert_rows(cur: Any, table: str, frame: pd.DataFrame) -> None:
    """Insert a frame into a table, names in normal capitals."""
    rows = frame.copy()
    for column in CASED_COLUMNS.get(table, ()):
        rows[column] = rows[column].map(cased_name)
    sql = f"INSERT INTO {table} ({', '.join(rows.columns)}) VALUES %s"
    execute_values(cur, sql, to_rows(rows), page_size=ROWS_PER_STATEMENT)


def load_lookups(cur: Any, df: pd.DataFrame) -> pd.DataFrame:
    """Load occupation categories and committees; return the committees."""
    names = pd.DataFrame({"name": df["occupation_category"].dropna().unique()})
    categories = numbered(names, ["name"], "occupation_category_id")
    insert_rows(cur, "occupation_categories", categories)
    df["occupation_category_id"] = ids_of(df[["occupation_category"]], categories[["name", "occupation_category_id"]])

    committees = numbered(pd.DataFrame(read_committees()), ["committee_short"], "committee_id")
    insert_rows(cur, "committees", committees)
    df["committee_id"] = ids_of(df[["recipient_committee"]], committees[["committee_short", "committee_id"]])
    return committees


def load_donors(cur: Any, df: pd.DataFrame) -> None:
    """Load each donor under their latest filing's name."""
    latest = df.sort_values(["contribution_receipt_date", "sub_id"], ascending=False).drop_duplicates("donor_key")
    names = {"contributor_first_name": "first_name", "contributor_last_name": "last_name"}
    donors = numbered(latest[["donor_key", "entity_type", *names]].rename(columns=names), ["donor_key"], "donor_id")
    insert_rows(cur, "donors", donors)
    df["donor_id"] = ids_of(df[["donor_key"]], donors[["donor_key", "donor_id"]])


def load_addresses(cur: Any, df: pd.DataFrame, offices: pd.DataFrame) -> pd.DataFrame:
    """Load each donor and office address once; return them."""
    columns = [*ADDRESS_TABLE_COLUMNS, "latitude", "longitude"]
    filed = df[[*ADDRESS_COLUMNS, "latitude", "longitude"]].set_axis(columns, axis=1)
    every = pd.concat([filed, offices[columns]]) if len(offices) else filed
    with_coordinates_first = every.sort_values("latitude", key=lambda latitude: latitude.isna(), kind="stable")
    addresses = numbered(
        with_coordinates_first.drop_duplicates(ADDRESS_TABLE_COLUMNS), ADDRESS_TABLE_COLUMNS, "address_id"
    )
    insert_rows(cur, "addresses", addresses)
    df["address_id"] = ids_of(df[ADDRESS_COLUMNS], addresses[[*ADDRESS_TABLE_COLUMNS, "address_id"]])
    return addresses


def load_employers(cur: Any, df: pd.DataFrame, offices: pd.DataFrame, addresses: pd.DataFrame) -> None:
    """Load the companies with their primary office."""
    offices = offices.assign(
        address_id=ids_of(offices[ADDRESS_TABLE_COLUMNS], addresses[[*ADDRESS_TABLE_COLUMNS, "address_id"]])
    )
    employers = numbered(pd.DataFrame({"name": employer_names(df)}), ["name"], "employer_id")
    employers["address_id"] = ids_of(employers[["name"]], offices[["employer_name", "address_id"]])
    insert_rows(cur, "employers", employers)
    df["employer_id"] = ids_of(df[["contributor_employer"]], employers[["name", "employer_id"]])
    df["previous_employer_id"] = ids_of(df[["previous_employer"]], employers[["name", "employer_id"]])


def load_donor_links(cur: Any, df: pd.DataFrame) -> None:
    """Load each donor's addresses and employments."""
    link = ["donor_id", "address_id"]
    links = numbered(df[link].drop_duplicates(), link, "donor_address_id")
    insert_rows(cur, "donor_addresses", links)
    df["donor_address_id"] = ids_of(df[link], links[[*link, "donor_address_id"]])

    employment = list(EMPLOYMENT_COLUMNS)
    filed = df.loc[df["entity_type"].eq("INDIVIDUAL"), employment].drop_duplicates()
    employments = numbered(filed, employment, "donor_employment_id")
    insert_rows(cur, "donor_employments", employments.rename(columns=EMPLOYMENT_COLUMNS))
    df["donor_employment_id"] = ids_of(df[employment], employments[[*employment, "donor_employment_id"]])


def load_contributions(cur: Any, df: pd.DataFrame) -> None:
    """Load every filing with its linked IDs."""
    columns = ["sub_id", "transaction_id", "donor_id", "committee_id", "donor_address_id", "donor_employment_id"]
    contributions = df[columns].assign(
        amount=df["contribution_receipt_amount"],
        receipt_date=pd.to_datetime(df["contribution_receipt_date"]).dt.date,
        election_cycle=pd.to_numeric(df["two_year_transaction_period"]).astype(int),
    )
    insert_rows(cur, "contributions", contributions)


def set_id_sequences(cur: Any) -> None:
    """Move each ID sequence past the IDs the loader wrote."""
    cur.execute(
        "SELECT table_name, column_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND column_default LIKE 'nextval%'"
    )
    for table, column in cur.fetchall():
        cur.execute(f"SELECT setval(pg_get_serial_sequence('{table}', '{column}'), max({column})) FROM {table}")


def load_reference_tables(cur: Any) -> None:
    """Load the state and ZIP reference tables."""
    for table, columns in REFERENCE_TABLES.items():
        frame = pd.read_csv(REFERENCE_DIR / f"{table}.csv", dtype=str, keep_default_na=False, na_values=[""])
        insert_rows(cur, table, frame[columns])
    cur.execute(
        "INSERT INTO zcta_state_rel (zcta5, state_fips) SELECT zcta5, left(county_fips, 2) FROM zcta_county_rel"
    )


def load_leadership(cur: Any, people: pd.DataFrame, committees: pd.DataFrame) -> None:
    """Load leadership.csv, one row per person and committee."""
    committee_ids = committees.set_index("committee_short")["committee_id"]
    rows = people.replace("", None).assign(
        committee_id=people["committee"].map(committee_ids).astype("Int64"),
        is_leader=people["is_leader"].eq("true"),
        is_key_accomplice=people["is_key_accomplice"].eq("true"),
        display_order=pd.to_numeric(people["display_order"]).astype("Int64"),
    )
    columns = ["committee_id", "is_leader", "is_key_accomplice", "first_name", "last_name"]
    insert_rows(cur, "leadership", rows[[*columns, "sign", "subtitle", "body_text", "image_path", "display_order"]])
