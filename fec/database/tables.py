"""Fill the database tables, each row through insert_rows."""

from typing import Any

import pandas as pd
from psycopg2.extras import execute_values

from fec import common, paths
from fec.database import display_case

ROWS_PER_STATEMENT = 5000

EMPLOYMENT_COLUMNS = {
    "donor_id": "donor_id",
    "employer_id": "employer_id",
    "contributor_occupation": "occupation",
    "employer_status": "employer_status",
    "previous_employer_id": "previous_employer_id",
    "occupation_category_id": "occupation_category_id",
}

CONTRIBUTION_COLUMNS = [
    "sub_id",
    "transaction_id",
    "donor_id",
    "committee_id",
    "donor_address_id",
    "donor_employment_id",
]

# Each table is loaded from <table>.csv with these columns.
REFERENCE_TABLES = {
    "us_states": ["state_fips", "code", "name"],
    "zip_centroids": ["zip", "lat", "lng", "source"],
    "zcta_county_rel": ["zcta5", "county_fips", "county_name"],
}


# Load categories and committees; set their IDs; return committees.
def load_categories_and_committees(cursor: Any, df: pd.DataFrame) -> pd.DataFrame:
    names = pd.DataFrame({"name": df["occupation_category"].dropna().unique()})
    categories = number_rows(names, ["name"], "occupation_category_id")
    insert_rows(cursor, "occupation_categories", categories)
    df["occupation_category_id"] = find_ids(df[["occupation_category"]], categories[["name", "occupation_category_id"]])

    committees = number_rows(pd.DataFrame(common.read_committees()), ["committee_short"], "committee_id")
    insert_rows(cursor, "committees", committees)
    df["committee_id"] = find_ids(df[["recipient_committee"]], committees[["committee_short", "committee_id"]])
    return committees


# Sort rows by their natural key; number them from one.
def number_rows(frame: pd.DataFrame, key: list[str], id_column: str) -> pd.DataFrame:
    rows = frame.sort_values(key, kind="stable").reset_index(drop=True)
    rows.insert(0, id_column, rows.index + 1)
    return rows


# Insert a frame into a table, names in normal capitals.
def insert_rows(cursor: Any, table: str, frame: pd.DataFrame) -> None:
    rows = frame.copy(deep=False)
    for column in display_case.CASED_COLUMNS.get(table, ()):
        rows[column] = rows[column].map(display_case.get_display_case)
    values = rows.astype(object).where(rows.notna(), None).itertuples(index=False, name=None)
    sql = f"INSERT INTO {table} ({', '.join(rows.columns)}) VALUES %s"
    execute_values(cursor, sql, values, page_size=ROWS_PER_STATEMENT)


# Match keys to the table's rows; return its last column.
def find_ids(key_columns: pd.DataFrame, table: pd.DataFrame) -> pd.array:
    columns = list(range(key_columns.shape[1]))
    table_keys = table.set_axis([*columns, "id"], axis=1).astype(dict.fromkeys(columns, object))
    found = key_columns.set_axis(columns, axis=1).astype(object).merge(table_keys, how="left")
    return pd.array(found["id"], dtype="Int64")


# Load donors (a hold group: latest name); set donor_id.
def load_donors(cursor: Any, df: pd.DataFrame) -> None:
    latest = df.sort_values(["contribution_receipt_date", "sub_id"], ascending=False).drop_duplicates("donor_key")
    names = {"contributor_first_name": "first_name", "contributor_last_name": "last_name"}
    donors = number_rows(latest[["donor_key", "entity_type", *names]].rename(columns=names), ["donor_key"], "donor_id")
    insert_rows(cursor, "donors", donors)
    df["donor_id"] = find_ids(df[["donor_key"]], donors[["donor_key", "donor_id"]])


# Load every address once; set address_id; return the rows.
def load_addresses(cursor: Any, df: pd.DataFrame, offices: pd.DataFrame) -> pd.DataFrame:
    address = list(common.ADDRESS_TABLE_COLUMNS)
    columns = [*address, *common.POINT_COLUMNS]
    filed = df[[*common.ADDRESS_COLUMNS, *common.POINT_COLUMNS]].set_axis(columns, axis=1)
    every = pd.concat([filed, offices[columns]])
    every[list(common.POINT_COLUMNS)] = every[list(common.POINT_COLUMNS)].astype(float)
    distinct = every.drop_duplicates()
    two_points = distinct.duplicated(address, keep=False)
    if two_points.any():
        raise ValueError(f"{two_points.sum() // 2} addresses carry two map points: run python geocode.py")
    addresses = number_rows(distinct, address, "address_id")
    insert_rows(cursor, "addresses", addresses)
    df["address_id"] = find_ids(df[list(common.ADDRESS_COLUMNS)], addresses[[*address, "address_id"]])
    return addresses


# Load companies with their primary office; set employer IDs.
def load_employers(cursor: Any, df: pd.DataFrame, offices: pd.DataFrame, address_rows: pd.DataFrame) -> None:
    address = list(common.ADDRESS_TABLE_COLUMNS)
    offices = offices.assign(address_id=find_ids(offices[address], address_rows[[*address, "address_id"]]))
    employers = number_rows(pd.DataFrame({"name": common.get_employer_names(df)}), ["name"], "employer_id")
    employers["address_id"] = find_ids(employers[["name"]], offices[["employer_name", "address_id"]])
    insert_rows(cursor, "employers", employers)
    employer_ids = employers[["name", "employer_id"]]
    df["employer_id"] = find_ids(df[["contributor_employer"]], employer_ids)
    df["previous_employer_id"] = find_ids(df[["previous_employer"]], employer_ids)


# Load donor addresses and employments; set their IDs.
def load_donor_links(cursor: Any, df: pd.DataFrame) -> None:
    link = ["donor_id", "address_id"]
    links = number_rows(df[link].drop_duplicates(), link, "donor_address_id")
    insert_rows(cursor, "donor_addresses", links)
    df["donor_address_id"] = find_ids(df[link], links[[*link, "donor_address_id"]])

    employment = list(EMPLOYMENT_COLUMNS)
    filed = df.loc[df["entity_type"].eq("INDIVIDUAL"), employment].drop_duplicates()
    employments = number_rows(filed, employment, "donor_employment_id")
    insert_rows(cursor, "donor_employments", employments.rename(columns=EMPLOYMENT_COLUMNS))
    df["donor_employment_id"] = find_ids(df[employment], employments[[*employment, "donor_employment_id"]])


# Load every filing with its linked IDs.
def load_contributions(cursor: Any, df: pd.DataFrame) -> None:
    contributions = df[CONTRIBUTION_COLUMNS].assign(
        amount=df["contribution_receipt_amount"],
        receipt_date=pd.to_datetime(df["contribution_receipt_date"]).dt.date,
        election_cycle=df["two_year_transaction_period"],
    )
    insert_rows(cursor, "contributions", contributions)


# Load the state and ZIP reference tables.
def load_reference_tables(cursor: Any) -> None:
    for table, columns in REFERENCE_TABLES.items():
        frame = common.read_text_csv(paths.REFERENCE_DIR / f"{table}.csv").replace("", None)
        insert_rows(cursor, table, frame[columns])
    cursor.execute(
        "INSERT INTO zcta_state_rel (zcta5, state_fips) SELECT zcta5, left(county_fips, 2) FROM zcta_county_rel"
    )


# Load leadership.csv, one row per person and committee.
def load_leadership(cursor: Any, people: pd.DataFrame, committees: pd.DataFrame) -> None:
    committee_ids = committees.set_index("committee_short")["committee_id"]
    rows = people.replace("", None).assign(
        committee_id=people["committee"].map(committee_ids).astype("Int64"),
        is_leader=people["is_leader"].eq("true"),
        is_key_accomplice=people["is_key_accomplice"].eq("true"),
        display_order=pd.to_numeric(people["display_order"]).astype("Int64"),
    )
    columns = ["committee_id", "is_leader", "is_key_accomplice", "first_name", "last_name", "city", "state_code"]
    insert_rows(cursor, "leadership", rows[[*columns, "sign", "subtitle", "body_text", "image_path", "display_order"]])


# Move each ID sequence past the IDs the loader wrote.
def set_id_sequences(cursor: Any) -> None:
    cursor.execute(
        "SELECT table_name, column_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND column_default LIKE 'nextval%'"
    )
    for table, column in cursor.fetchall():
        cursor.execute(f"SELECT setval(pg_get_serial_sequence('{table}', '{column}'), max({column})) FROM {table}")
