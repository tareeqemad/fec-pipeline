"""Fill the database tables, each row through insert_rows."""

from typing import Any

import pandas as pd
from psycopg2.extras import execute_values

from fec.clean.addresses import standard_address
from fec.clean.work import CompanyNames, reviewed_employer_name
from fec.common import ADDRESS_COLUMNS, REFERENCE_DIR, read_committees, read_text_csv

ADDRESS_TRUST_VALUES = frozenset({"verified", "grounded", "corroborated", "uncorroborated"})

PUBLISHABLE_ADDRESS_TRUST = frozenset({"verified", "grounded"})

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


def publishable_offices(locations: pd.DataFrame) -> list[dict]:
    """Return each company's publishable primary office, standardized."""
    offices = []
    for row in locations.to_dict("records"):
        has_place = bool(row["employer_address"].strip() or row["employer_city"].strip())
        is_primary = row["is_primary"].lower() == "true"
        if not (is_primary and has_place and row["address_trust"] in PUBLISHABLE_ADDRESS_TRUST):
            continue
        filed = (row["employer_address"], "", row["employer_city"], row["employer_state"], row["employer_zip"])
        street_1, street_2, city, state, zip_code = (_text_or_none(part) for part in standard_address(*filed))
        offices.append(
            {
                "employer_name": row["employer_name"],
                "address": (street_1, street_2, city, state, zip_code),
                "latitude": _coordinate_or_none(row["employer_latitude"]),
                "longitude": _coordinate_or_none(row["employer_longitude"]),
            }
        )
    return offices


def missing_as_none(frame: pd.DataFrame) -> pd.DataFrame:
    """Return the frame with None for missing values."""
    return frame.astype(object).where(frame.notna(), None)


def to_rows(frame: pd.DataFrame) -> list[tuple]:
    """Return the frame's rows as tuples."""
    return list(missing_as_none(frame).itertuples(index=False, name=None))


def row_keys(frame: pd.DataFrame) -> list:
    """Return each row as insert_rows keys it."""
    rows = to_rows(frame)
    return [row[0] for row in rows] if len(frame.columns) == 1 else rows


def insert_rows(cur: Any, table: str, frame: pd.DataFrame, returning: str = "", key: list[str] | None = None) -> dict:
    """Insert a frame into a table; return new IDs."""
    columns = ", ".join(frame.columns)
    sql = f"INSERT INTO {table} ({columns}) VALUES %s"
    rows = to_rows(frame)
    if not returning:
        execute_values(cur, sql, rows, page_size=ROWS_PER_STATEMENT)
        return {}
    key = key or list(frame.columns)
    sql += f" RETURNING {returning}, {', '.join(key)}"
    inserted = execute_values(cur, sql, rows, page_size=ROWS_PER_STATEMENT, fetch=True)
    return {(row[1] if len(key) == 1 else row[1:]): row[0] for row in inserted}


def load_lookups(cur: Any, df: pd.DataFrame) -> dict[str, int]:
    """Load occupation categories and committees; return committee IDs."""
    categories = pd.DataFrame({"name": sorted(df["occupation_category"].dropna().unique())})
    category_ids = insert_rows(cur, "occupation_categories", categories, "occupation_category_id")
    df["occupation_category_id"] = df["occupation_category"].map(category_ids)

    committee_ids = insert_rows(cur, "committees", pd.DataFrame(read_committees()), "committee_id", ["committee_short"])
    committee_ids.pop(None, None)
    df["committee_id"] = df["recipient_committee"].map(committee_ids).astype("Int64")
    return committee_ids


def load_donors(cur: Any, df: pd.DataFrame) -> dict[str, int]:
    """Load each donor under their latest filing's name."""
    latest = df.sort_values(["contribution_receipt_date", "sub_id"], ascending=False).drop_duplicates("donor_key")
    latest = latest.sort_values("donor_key")
    unnamed = latest["contributor_last_name"].isna() & latest["entity_type"].ne("INDIVIDUAL")
    latest.loc[unnamed, "contributor_last_name"] = latest["contributor_name"]
    names = {"contributor_first_name": "first_name", "contributor_last_name": "last_name"}
    donors = latest[["donor_key", "entity_type", *names, "identity_status"]].rename(columns=names)
    donor_ids = insert_rows(cur, "donors", donors, "donor_id", ["donor_key"])
    df["donor_id"] = df["donor_key"].map(donor_ids)
    return donor_ids


def load_name_forms(cur: Any, df: pd.DataFrame) -> None:
    """Load each name a donor filed under, with its filings."""
    forms = df.groupby(["donor_id", "contributor_name_filed"]).size().rename("filings").reset_index()
    insert_rows(cur, "donor_name_forms", forms.rename(columns={"contributor_name_filed": "name_form"}))


def employer_names(df: pd.DataFrame) -> list[str]:
    """Return the companies the filings name."""
    return sorted(set(df["contributor_employer"].dropna()) | set(df["previous_employer"].dropna()))


def load_addresses(cur: Any, df: pd.DataFrame, offices: list[dict]) -> dict[tuple, int]:
    """Load each donor and office address once."""
    columns = [*ADDRESS_COLUMNS, "latitude", "longitude"]
    filed = df.drop_duplicates(columns).sort_values(ADDRESS_COLUMNS, kind="stable")[columns]
    office_rows = pd.DataFrame([(*office["address"], office["latitude"], office["longitude"]) for office in offices])
    in_order = pd.concat([filed, office_rows.set_axis(columns, axis=1) if offices else None])
    with_coordinates_first = in_order.sort_values("latitude", key=lambda latitude: latitude.isna(), kind="stable")
    addresses = with_coordinates_first.drop_duplicates(ADDRESS_COLUMNS).set_axis(
        [*ADDRESS_TABLE_COLUMNS, "latitude", "longitude"], axis=1
    )
    address_ids = insert_rows(cur, "addresses", addresses, "address_id", ADDRESS_TABLE_COLUMNS)
    df["address_id"] = [address_ids[address] for address in row_keys(df[ADDRESS_COLUMNS])]
    return address_ids


def load_employers(cur: Any, df: pd.DataFrame, offices: list[dict], address_ids: dict[tuple, int]) -> None:
    """Load the companies with their primary office."""
    office_ids = {office["employer_name"]: address_ids[office["address"]] for office in offices}
    employers = pd.DataFrame({"name": employer_names(df)})
    employers["address_id"] = employers["name"].map(office_ids).astype("Int64")
    employer_ids = insert_rows(cur, "employers", employers, "employer_id", ["name"])
    df["employer_id"] = df["contributor_employer"].map(employer_ids).astype("Int64")
    df["previous_employer_id"] = df["previous_employer"].map(employer_ids).astype("Int64")


def load_donor_links(cur: Any, df: pd.DataFrame) -> None:
    """Load each donor's addresses and employments."""
    links = df[["donor_id", "address_id"]]
    address_link_ids = insert_rows(cur, "donor_addresses", links.drop_duplicates(), "donor_address_id")
    df["donor_address_id"] = [address_link_ids[link] for link in row_keys(links)]

    employments = df.loc[df["entity_type"].eq("INDIVIDUAL"), list(EMPLOYMENT_COLUMNS)].drop_duplicates()
    employment_ids = insert_rows(
        cur, "donor_employments", employments.rename(columns=EMPLOYMENT_COLUMNS), "donor_employment_id"
    )
    filing_ids = [employment_ids.get(key) for key in row_keys(df[list(EMPLOYMENT_COLUMNS)])]
    df["donor_employment_id"] = pd.array(filing_ids, dtype="Int64")


def load_contributions(cur: Any, df: pd.DataFrame) -> None:
    """Load every filing with its linked IDs."""
    columns = ["sub_id", "transaction_id", "donor_id", "committee_id", "donor_address_id", "donor_employment_id"]
    contributions = df[columns].assign(
        amount=df["contribution_receipt_amount"],
        receipt_date=pd.to_datetime(df["contribution_receipt_date"]).dt.date,
        election_cycle=pd.to_numeric(df["two_year_transaction_period"]).astype(int),
    )
    insert_rows(cur, "contributions", contributions)


def load_reference_tables(cur: Any) -> None:
    """Load the state and ZIP reference tables."""
    for table, columns in REFERENCE_TABLES.items():
        frame = pd.read_csv(REFERENCE_DIR / f"{table}.csv", dtype=str, keep_default_na=False, na_values=[""])
        insert_rows(cur, table, frame[columns])
    cur.execute(
        "INSERT INTO zcta_state_rel (zcta5, state_fips) SELECT zcta5, left(county_fips, 2) FROM zcta_county_rel"
    )


def load_leadership(cur: Any, donor_ids: dict, committee_ids: dict) -> None:
    """Load leadership.csv, one row per person and committee."""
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
    unknown_keys = people[people["donor_key"].ne("") & ~people["donor_key"].isin(donor_ids)]
    if len(unknown_keys):
        raise ValueError(
            f"leadership.csv names donor keys the cleaned file lacks, for {names[unknown_keys.index].tolist()}; "
            "update donor_key"
        )
    unknown_committees = sorted(set(people["committee"]) - set(committee_ids) - {""})
    if unknown_committees:
        raise ValueError(f"leadership.csv names unknown committees {unknown_committees}")
    rows = people.replace("", None).assign(
        donor_id=people["donor_key"].map(donor_ids).astype("Int64"),
        committee_id=people["committee"].map(committee_ids).astype("Int64"),
        is_leader=people["is_leader"].eq("true"),
        is_key_accomplice=people["is_key_accomplice"].eq("true"),
        display_order=pd.to_numeric(people["display_order"]).astype("Int64"),
    )
    columns = ["donor_id", "committee_id", "is_leader", "is_key_accomplice", "first_name", "last_name"]
    insert_rows(cur, "leadership", rows[[*columns, "sign", "subtitle", "body_text", "image_path", "display_order"]])
