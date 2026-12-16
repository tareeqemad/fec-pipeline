"""Fill the database tables, each row through insert_rows."""

from typing import Any

import pandas as pd
from psycopg2.extras import execute_values

from fec.clean.addresses import standard_address
from fec.clean.work import CompanyNames, reviewed_employer_name
from fec.common import ADDRESS_COLUMNS, REFERENCE_DIR, read_committees, read_text_csv
from fec.database.display_names import CASED_COLUMNS, cased_name

ADDRESS_TRUST_VALUES = frozenset({"verified", "grounded", "corroborated", "uncorroborated"})

PUBLISHABLE_ADDRESS_TRUST = frozenset({"verified", "grounded"})

ROWS_PER_STATEMENT = 5000

ADDRESS_TABLE_COLUMNS = ["street_1", "street_2", "city", "state_code", "zip_code"]

OFFICE_COLUMNS = ["employer_name", *ADDRESS_TABLE_COLUMNS, "latitude", "longitude"]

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


def _text_or_none(text: str) -> str | None:
    """Return the text, or None when it is blank."""
    return text if text.strip() else None


def _coordinate_or_none(text: str) -> float | None:
    """Return the coordinate as a number, or None."""
    return float(text) if text.strip() else None


def offices_under_reviewed_names(locations: pd.DataFrame, company_names: CompanyNames) -> pd.DataFrame:
    """Put each office under its company's reviewed name."""
    reviewed = locations["employer_name"].map(lambda name: reviewed_employer_name(name, company_names))
    offices = locations.assign(employer_name=reviewed, joined=reviewed.ne(locations["employer_name"]))
    offices = offices.sort_values("joined", kind="stable")
    address = ["employer_name", "employer_address", "employer_city", "employer_state", "employer_zip"]
    no_address = offices["employer_address"].str.strip().eq("") & offices["employer_city"].str.strip().eq("")
    offices = offices[~(offices["joined"] & (no_address | offices.duplicated(address)))]
    primary = offices["is_primary"].str.lower().eq("true")
    first_primary = offices[primary].drop_duplicates("employer_name").index
    offices.loc[primary & offices["joined"] & ~offices.index.isin(first_primary), "is_primary"] = "False"
    return offices.drop(columns="joined")


def check_employer_locations(locations: pd.DataFrame) -> None:
    """Stop on a company without exactly one primary office."""
    is_primary = locations["is_primary"].str.lower()
    if not is_primary.eq("true").groupby(locations["employer_name"]).sum().eq(1).all():
        raise ValueError("each employer must have exactly one primary location row")
    if not is_primary.isin(["true", "false"]).all():
        raise ValueError("employer_locations.csv contains an invalid is_primary value")
    has_address = locations["employer_address"].str.strip().ne("")
    if (has_address & ~locations["address_trust"].str.strip().isin(ADDRESS_TRUST_VALUES)).any():
        raise ValueError("employer_locations.csv contains an invalid address_trust value")


def publishable_offices(locations: pd.DataFrame) -> pd.DataFrame:
    """Return each company's publishable primary office, standardized."""
    offices = []
    for row in locations.to_dict("records"):
        has_place = bool(row["employer_address"].strip() or row["employer_city"].strip())
        is_primary = row["is_primary"].lower() == "true"
        if not (is_primary and has_place and row["address_trust"] in PUBLISHABLE_ADDRESS_TRUST):
            continue
        filed = (row["employer_address"], "", row["employer_city"], row["employer_state"], row["employer_zip"])
        address = [_text_or_none(part) for part in standard_address(*filed)]
        coordinates = [_coordinate_or_none(row["employer_latitude"]), _coordinate_or_none(row["employer_longitude"])]
        offices.append([row["employer_name"], *address, *coordinates])
    return pd.DataFrame(offices, columns=OFFICE_COLUMNS)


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
    unnamed = latest["contributor_last_name"].isna() & latest["entity_type"].ne("INDIVIDUAL")
    latest.loc[unnamed, "contributor_last_name"] = latest["contributor_name"]
    names = {"contributor_first_name": "first_name", "contributor_last_name": "last_name"}
    donors = numbered(latest[["donor_key", "entity_type", *names]].rename(columns=names), ["donor_key"], "donor_id")
    insert_rows(cur, "donors", donors)
    df["donor_id"] = ids_of(df[["donor_key"]], donors[["donor_key", "donor_id"]])


def employer_names(df: pd.DataFrame) -> list[str]:
    """Return the companies the filings name."""
    return sorted(set(df["contributor_employer"].dropna()) | set(df["previous_employer"].dropna()))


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


def load_leadership(cur: Any, committees: pd.DataFrame) -> None:
    """Load leadership.csv, one row per person and committee."""
    committee_ids = committees.set_index("committee_short")["committee_id"]
    people = read_text_csv(REFERENCE_DIR / "leadership.csv")
    names = people["first_name"] + " " + people["last_name"]
    for flag in ["is_leader", "is_key_accomplice"]:
        people[flag] = people[flag].str.lower()
        invalid = ~people[flag].isin(["true", "false"])
        if invalid.any():
            raise ValueError(f"leadership.csv has an {flag} that is not true or false, for {names[invalid].tolist()}")
    no_role = people["is_leader"].eq("false") & people["is_key_accomplice"].eq("false")
    if no_role.any():
        raise ValueError(
            f"leadership.csv has a row that is neither leader nor key accomplice, for {names[no_role].tolist()}"
        )
    unknown_committees = sorted(set(people["committee"]) - set(committee_ids.index) - {""})
    if unknown_committees:
        raise ValueError(f"leadership.csv names unknown committees {unknown_committees}")
    rows = people.replace("", None).assign(
        committee_id=people["committee"].map(committee_ids).astype("Int64"),
        is_leader=people["is_leader"].eq("true"),
        is_key_accomplice=people["is_key_accomplice"].eq("true"),
        display_order=pd.to_numeric(people["display_order"]).astype("Int64"),
    )
    columns = ["committee_id", "is_leader", "is_key_accomplice", "first_name", "last_name"]
    insert_rows(cur, "leadership", rows[[*columns, "sign", "subtitle", "body_text", "image_path", "display_order"]])
