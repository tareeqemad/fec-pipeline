"""Build the rows of every database table, and insert them."""

from typing import Any

import pandas as pd
from psycopg2.extras import execute_values

from fec.database import display_case
from fec.shared import committee_list, files, filing_columns, paths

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
    "earmarked_committee_id",
]

# Each table is loaded from <table>.csv with these columns.
REFERENCE_TABLES = {
    "us_states": ["state_fips", "code", "name"],
    "zip_centroids": ["zip", "lat", "lng", "source"],
    "zcta_county_rel": ["zcta5", "county_fips", "county_name"],
}


# Build every table's rows, in the order they are inserted.
def build_tables(df: pd.DataFrame, offices: pd.DataFrame, people: pd.DataFrame) -> dict[str, pd.DataFrame]:
    filings = df.copy(deep=False)
    names = pd.DataFrame({"name": df["occupation_category"].dropna().unique()})
    categories = number_rows(names, ["name"], "occupation_category_id")
    committees = number_rows(pd.DataFrame(committee_list.read_committees()), ["committee_short"], "committee_id")
    donors = _build_donors(df)
    addresses = _build_addresses(df, offices)
    employers = _build_employers(df, offices, addresses)

    category_ids = categories[["name", "occupation_category_id"]]
    committee_ids = committees[["committee_short", "committee_id"]]
    address_ids = addresses[[*filing_columns.ADDRESS_TABLE_COLUMNS, "address_id"]]
    employer_ids = employers[["name", "employer_id"]]
    filings["occupation_category_id"] = find_ids(df[["occupation_category"]], category_ids)
    filings["committee_id"] = find_ids(df[["recipient_committee"]], committee_ids)
    filings["donor_id"] = find_ids(df[["donor_key"]], donors[["donor_key", "donor_id"]])
    filings["address_id"] = find_ids(df[list(filing_columns.ADDRESS_COLUMNS)], address_ids)
    filings["employer_id"] = find_ids(df[["contributor_employer"]], employer_ids)
    filings["previous_employer_id"] = find_ids(df[["previous_employer"]], employer_ids)

    link = ["donor_id", "address_id"]
    donor_addresses = number_rows(filings[link].drop_duplicates(), link, "donor_address_id")
    filings["donor_address_id"] = find_ids(filings[link], donor_addresses[[*link, "donor_address_id"]])

    employment = list(EMPLOYMENT_COLUMNS)
    individuals = filings.loc[df["entity_type"].eq("INDIVIDUAL"), employment]
    employments = number_rows(individuals.drop_duplicates(), employment, "donor_employment_id")
    filings["donor_employment_id"] = find_ids(filings[employment], employments[[*employment, "donor_employment_id"]])

    return {
        "occupation_categories": categories,
        "committees": committees,
        "donors": donors,
        "addresses": addresses,
        "employers": employers,
        "donor_addresses": donor_addresses,
        "donor_employments": employments.rename(columns=EMPLOYMENT_COLUMNS),
        "earmarked_committees": files.read_text_csv(paths.EARMARKED_COMMITTEES).replace("", None),
        "contributions": _build_contributions(filings),
        **_read_reference_tables(),
        "leadership": _build_leadership(people, committees),
    }


# Sort rows by their natural key; number them from one.
def number_rows(frame: pd.DataFrame, key: list[str], id_column: str) -> pd.DataFrame:
    rows = frame.sort_values(key, kind="stable").reset_index(drop=True)
    rows.insert(0, id_column, rows.index + 1)
    return rows


# Match keys to the table's rows; return its last column.
def find_ids(key_columns: pd.DataFrame, table: pd.DataFrame) -> pd.array:
    columns = list(range(key_columns.shape[1]))
    table_keys = table.set_axis([*columns, "id"], axis=1).astype(dict.fromkeys(columns, object))
    found = key_columns.set_axis(columns, axis=1).astype(object).merge(table_keys, how="left")
    return pd.array(found["id"], dtype="Int64")


# List every donor once.
def _build_donors(df: pd.DataFrame) -> pd.DataFrame:
    names = {"contributor_first_name": "first_name", "contributor_last_name": "last_name"}
    filed = df[["donor_key", "entity_type", *names]].rename(columns=names)
    return number_rows(filed.drop_duplicates(), ["donor_key"], "donor_id")


# List every address of the filings and offices once.
def _build_addresses(df: pd.DataFrame, offices: pd.DataFrame) -> pd.DataFrame:
    address = list(filing_columns.ADDRESS_TABLE_COLUMNS)
    columns = [*address, *filing_columns.POINT_COLUMNS]
    filed = df[[*filing_columns.ADDRESS_COLUMNS, *filing_columns.POINT_COLUMNS]].set_axis(columns, axis=1)
    every = pd.concat([filed, offices[columns]])
    every[list(filing_columns.POINT_COLUMNS)] = every[list(filing_columns.POINT_COLUMNS)].astype(float)
    distinct = every.drop_duplicates()
    two_points = distinct.duplicated(address, keep=False)
    if two_points.any():
        raise ValueError(f"{two_points.sum() // 2} addresses carry two map points: run python geocode.py")
    return number_rows(distinct, address, "address_id")


# List every company once, with its primary office.
def _build_employers(df: pd.DataFrame, offices: pd.DataFrame, addresses: pd.DataFrame) -> pd.DataFrame:
    address = list(filing_columns.ADDRESS_TABLE_COLUMNS)
    office_ids = find_ids(offices[address], addresses[[*address, "address_id"]])
    employers = number_rows(pd.DataFrame({"name": filing_columns.get_employer_names(df)}), ["name"], "employer_id")
    employers["address_id"] = find_ids(employers[["name"]], offices[["employer_name"]].assign(address_id=office_ids))
    return employers


# List every filing with its linked IDs.
def _build_contributions(filings: pd.DataFrame) -> pd.DataFrame:
    return filings[CONTRIBUTION_COLUMNS].assign(
        amount=filings["contribution_receipt_amount"],
        receipt_date=pd.to_datetime(filings["contribution_receipt_date"]).dt.date,
        election_cycle=filings["two_year_transaction_period"],
    )


# Read the state and ZIP tables; add each ZIP's states.
def _read_reference_tables() -> dict[str, pd.DataFrame]:
    built = {}
    for table, columns in REFERENCE_TABLES.items():
        built[table] = files.read_text_csv(paths.REFERENCE_DIR / f"{table}.csv").replace("", None)[columns]
    counties = built["zcta_county_rel"]
    built["zcta_state_rel"] = counties[["zcta5"]].assign(state_fips=counties["county_fips"].str[:2])
    return built


# List leadership.csv, one row per person and committee.
def _build_leadership(people: pd.DataFrame, committees: pd.DataFrame) -> pd.DataFrame:
    committee_ids = committees.set_index("committee_short")["committee_id"]
    rows = people.replace("", None).assign(
        committee_id=people["committee"].map(committee_ids).astype("Int64"),
        is_leader=people["is_leader"].eq("true"),
        is_key_accomplice=people["is_key_accomplice"].eq("true"),
        display_order=pd.to_numeric(people["display_order"]).astype("Int64"),
    )
    columns = ["committee_id", "is_leader", "is_key_accomplice", "first_name", "last_name", "city", "state_code"]
    return rows[[*columns, "sign", "subtitle", "body_text", "image_path", "display_order"]]


# Insert a frame into a table, names in normal capitals.
def insert_rows(cursor: Any, table: str, frame: pd.DataFrame) -> None:
    rows = frame.copy(deep=False)
    for column in display_case.CASED_COLUMNS.get(table, ()):
        rows[column] = rows[column].map(display_case.get_display_case)
    values = rows.astype(object).where(rows.notna(), None).itertuples(index=False, name=None)
    sql = f"INSERT INTO {table} ({', '.join(rows.columns)}) VALUES %s"
    execute_values(cursor, sql, values, page_size=ROWS_PER_STATEMENT)


# Move each ID sequence past the IDs the loader wrote.
def set_id_sequences(cursor: Any) -> None:
    cursor.execute(
        "SELECT table_name, column_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND column_default LIKE 'nextval%'"
    )
    for table, column in cursor.fetchall():
        cursor.execute(f"SELECT setval(pg_get_serial_sequence('{table}', '{column}'), max({column})) FROM {table}")
