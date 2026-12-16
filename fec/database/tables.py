"""Fill the tables: every row goes in through insert_rows, in the order pipeline.py calls the loaders.

Each loader of the filing tables adds the IDs it created to df as a new column, which the next one reads.
The filings come as clean.py decided them: a company only on a working filing, a previous one only on a retired one.
Company offices: each company's primary office, when it is publishable, under the company's reviewed name.
"""

from typing import Any

import pandas as pd
from psycopg2.extras import execute_values

from fec.clean.addresses import standard_address
from fec.clean.work import CompanyNames, reviewed_employer_name
from fec.common import ADDRESS_COLUMNS, REFERENCE_DIR, read_committees

# How far a company address is proven; only the first two are published.
ADDRESS_TRUST_VALUES = frozenset({"verified", "grounded", "corroborated", "uncorroborated"})

PUBLISHABLE_ADDRESS_TRUST = frozenset({"verified", "grounded"})


def _text_or_none(text: str) -> str | None:
    return text if text.strip() else None


def _coordinate_or_none(text: str) -> float | None:
    return float(text) if text.strip() else None


def offices_under_reviewed_names(locations: pd.DataFrame, company_names: CompanyNames) -> pd.DataFrame:
    """Put each office under its company's reviewed name, so a rule that joins two spellings joins their offices.

    A row that comes from a joined spelling is dropped when it has no address or repeats one the company has,
    and its primary mark gives way to the company's own primary office.
    """
    reviewed = locations["employer_name"].map(lambda name: reviewed_employer_name(name, company_names))
    offices = locations.assign(employer_name=reviewed, joined=reviewed.ne(locations["employer_name"]))
    # The company's own rows first, in file order; then the rows of its other spellings.
    offices = offices.sort_values("joined", kind="stable")
    address = ["employer_name", "employer_address", "employer_city", "employer_state", "employer_zip"]
    no_address = offices["employer_address"].str.strip().eq("") & offices["employer_city"].str.strip().eq("")
    offices = offices[~(offices["joined"] & (no_address | offices.duplicated(address)))]
    primary = offices["is_primary"].str.lower().eq("true")
    first_primary = offices[primary].drop_duplicates("employer_name").index
    offices.loc[primary & offices["joined"] & ~offices.index.isin(first_primary), "is_primary"] = "False"
    return offices.drop(columns="joined")


def check_employer_locations(locations: pd.DataFrame) -> None:
    """Stop on a company with no or two primary offices, or an office of unknown trust."""
    is_primary = locations["is_primary"].str.lower()
    if not is_primary.eq("true").groupby(locations["employer_name"]).sum().eq(1).all():
        raise ValueError("each employer must have exactly one primary location row")
    if not is_primary.isin(["true", "false"]).all():
        raise ValueError("employer_locations.csv contains an invalid is_primary value")
    has_address = locations["employer_address"].str.strip().ne("")
    if (has_address & ~locations["address_trust"].str.strip().isin(ADDRESS_TRUST_VALUES)).any():
        raise ValueError("employer_locations.csv contains an invalid address_trust value")


def publishable_offices(locations: pd.DataFrame) -> list[dict]:
    """Return the primary office of each company, when it is publishable, in the standard form of the filings.

    The office's street is read like a filed one: the unit goes to the second street line (848 BRICKELL AVE PH1 is
    848 BRICKELL AVE, # PH1), so an office at a donor's address is that address.
    """
    offices = []
    for row in locations.to_dict("records"):
        # A town alone is a location; a row with neither street nor town is not.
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


ROWS_PER_STATEMENT = 5000

# The address columns of the addresses table, in the order of ADDRESS_COLUMNS.
ADDRESS_FIELDS = ["street_1", "street_2", "city", "state_code", "zip_code"]

# Filing column and the donor_employments column it fills; together they are the table's UNIQUE key.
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


def missing_as_none(frame: pd.DataFrame) -> pd.DataFrame:
    """Return the frame with Python values, None where a value is missing."""
    return frame.astype(object).where(frame.notna(), None)


def to_rows(frame: pd.DataFrame) -> list[tuple]:
    """Return the frame's rows as tuples, None where a value is missing."""
    return list(missing_as_none(frame).itertuples(index=False, name=None))


def row_keys(frame: pd.DataFrame) -> list:
    """Return each row as insert_rows keys it: a tuple, or one value alone when the frame has one column."""
    rows = to_rows(frame)
    return [row[0] for row in rows] if len(frame.columns) == 1 else rows


def insert_rows(cur: Any, table: str, frame: pd.DataFrame, returning: str = "", key: list[str] | None = None) -> dict:
    """Insert the frame into table, its columns named as the table's.

    With returning, the ID column, return each new ID by the row's values in the key columns (all by default).
    """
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
    """Load the occupation categories and the committees, add their IDs to df and return committee IDs by short name."""
    categories = pd.DataFrame({"name": sorted(df["occupation_category"].dropna().unique())})
    category_ids = insert_rows(cur, "occupation_categories", categories, "occupation_category_id")
    df["occupation_category_id"] = df["occupation_category"].map(category_ids)

    # committees.csv has the columns of the committees table.
    committee_ids = insert_rows(cur, "committees", pd.DataFrame(read_committees()), "committee_id", ["committee_short"])
    # A committee with no short name receives no filing and no roster names it.
    committee_ids.pop(None, None)
    df["committee_id"] = df["recipient_committee"].map(committee_ids).astype("Int64")
    return committee_ids


def load_donors(cur: Any, df: pd.DataFrame) -> dict[str, int]:
    """Load each donor as named on their latest filing (the higher sub_id on one day); return the IDs by donor key."""
    latest = df.sort_values(["contribution_receipt_date", "sub_id"], ascending=False).drop_duplicates("donor_key")
    latest = latest.sort_values("donor_key")
    # A committee or organization has only a full name; it is stored as the last name.
    unnamed = latest["contributor_last_name"].isna() & latest["entity_type"].ne("INDIVIDUAL")
    latest.loc[unnamed, "contributor_last_name"] = latest["contributor_name"]
    names = {"contributor_first_name": "first_name", "contributor_last_name": "last_name"}
    donors = latest[["donor_key", "entity_type", *names, "identity_status"]].rename(columns=names)
    donor_ids = insert_rows(cur, "donors", donors, "donor_id", ["donor_key"])
    df["donor_id"] = df["donor_key"].map(donor_ids)
    return donor_ids


def employer_names(df: pd.DataFrame) -> list[str]:
    """Return the companies the filings name: current employers, and the previous ones of retired filings."""
    return sorted(set(df["contributor_employer"].dropna()) | set(df["previous_employer"].dropna()))


def load_addresses(cur: Any, df: pd.DataFrame, offices: list[dict]) -> dict[tuple, int]:
    """Load each donor and office address once, add address_id to df and return the IDs by address."""
    columns = [*ADDRESS_COLUMNS, "latitude", "longitude"]
    filed = df.drop_duplicates(columns).sort_values(ADDRESS_COLUMNS, kind="stable")[[*columns, "sub_id"]]
    office_rows = pd.DataFrame([(*office["address"], office["latitude"], office["longitude"]) for office in offices])
    # An address keeps the first coordinates found for it: a filing's, then a company office's, then a roster's.
    in_order = pd.concat(
        [
            filed.loc[filed["sub_id"].notna(), columns],
            office_rows.set_axis(columns, axis=1) if offices else None,
            filed.loc[filed["sub_id"].isna(), columns],
        ]
    )
    with_coordinates_first = in_order.sort_values("latitude", key=lambda latitude: latitude.isna(), kind="stable")
    addresses = with_coordinates_first.drop_duplicates(ADDRESS_COLUMNS).set_axis(
        [*ADDRESS_FIELDS, "latitude", "longitude"], axis=1
    )
    address_ids = insert_rows(cur, "addresses", addresses, "address_id", ADDRESS_FIELDS)
    df["address_id"] = [address_ids[address] for address in row_keys(df[ADDRESS_COLUMNS])]
    return address_ids


def load_employers(cur: Any, df: pd.DataFrame, offices: list[dict], address_ids: dict[tuple, int]) -> None:
    """Load the companies with their primary office and add employer_id and previous_employer_id to df."""
    office_ids = {office["employer_name"]: address_ids[office["address"]] for office in offices}
    employers = pd.DataFrame({"name": employer_names(df)})
    employers["address_id"] = employers["name"].map(office_ids).astype("Int64")
    employer_ids = insert_rows(cur, "employers", employers, "employer_id", ["name"])
    df["employer_id"] = df["contributor_employer"].map(employer_ids).astype("Int64")
    df["previous_employer_id"] = df["previous_employer"].map(employer_ids).astype("Int64")


def load_donor_links(cur: Any, df: pd.DataFrame) -> None:
    """Load each donor's addresses and distinct employments; add donor_address_id and donor_employment_id to df."""
    links = df[["donor_id", "address_id"]]
    address_link_ids = insert_rows(cur, "donor_addresses", links.drop_duplicates(), "donor_address_id")
    df["donor_address_id"] = [address_link_ids[link] for link in row_keys(links)]

    # Committees and organizations have no employment.
    employments = df.loc[df["entity_type"].eq("INDIVIDUAL"), list(EMPLOYMENT_COLUMNS)].drop_duplicates()
    employment_ids = insert_rows(
        cur, "donor_employments", employments.rename(columns=EMPLOYMENT_COLUMNS), "donor_employment_id"
    )
    filing_ids = [employment_ids.get(key) for key in row_keys(df[list(EMPLOYMENT_COLUMNS)])]
    df["donor_employment_id"] = pd.array(filing_ids, dtype="Int64")


def load_contributions(cur: Any, df: pd.DataFrame) -> None:
    """Load every filing with the IDs of its donor, committee, donor address and employment."""
    filings = df[df["sub_id"].notna()]
    columns = ["sub_id", "transaction_id", "donor_id", "committee_id", "donor_address_id", "donor_employment_id"]
    contributions = filings[columns].assign(
        amount=filings["contribution_receipt_amount"],
        receipt_date=pd.to_datetime(filings["contribution_receipt_date"]).dt.date,
        election_cycle=pd.to_numeric(filings["two_year_transaction_period"]).astype(int),
    )
    insert_rows(cur, "contributions", contributions)


def load_reference_tables(cur: Any) -> None:
    """Load the state and ZIP reference CSV files, then the state of each ZIP area."""
    for table, columns in REFERENCE_TABLES.items():
        frame = pd.read_csv(REFERENCE_DIR / f"{table}.csv", dtype=str, keep_default_na=False, na_values=[""])
        insert_rows(cur, table, frame[columns])
    # The state of a ZIP area is the state of its county: a county FIPS code starts with its state's.
    cur.execute(
        "INSERT INTO zcta_state_rel (zcta5, state_fips) SELECT zcta5, left(county_fips, 2) FROM zcta_county_rel"
    )


def load_roster_tables(cur: Any, people: pd.DataFrame, donor_ids: dict, committee_ids: dict) -> None:
    """Load the images, the leaders with their committees, and the key accomplices' cards.

    The people are read by fec/database/rosters.py; those the filings do not know were loaded as donors first.
    """
    people = missing_as_none(people.replace("", None).assign(donor_id=people["donor_key"].map(donor_ids)))
    leaders = people[people["roster"].eq("leaders")]
    memberships = [
        (donor_id, short_name)
        for donor_id, text in zip(leaders["donor_id"], leaders["committee_ids"], strict=True)
        # A leader's committees are written as {AIPAC,DMFI}; blank for a leader of no committee.
        for short_name in (name.strip() for name in (text or "").strip("{}").split(","))
        if short_name
    ]
    cards = people[people["roster"].eq("key_accomplices")].copy()
    named = {name for _, name in memberships} | set(cards["card_committee"].dropna())
    unknown = sorted(named - set(committee_ids))
    if unknown:
        raise ValueError(f"The rosters name unknown committees {unknown}; use one of {sorted(committee_ids)}")

    # A person on both rosters keeps the image of the roster loaded last.
    images = people.dropna(subset="image_path").drop_duplicates("donor_id", keep="last")
    insert_rows(cur, "donor_images", images[["donor_id", "image_path"]])

    leader_ids = insert_rows(cur, "leaders", leaders[["donor_id"]], "leader_id")
    rows = [(leader_ids[donor_id], committee_ids[name]) for donor_id, name in memberships]
    insert_rows(cur, "leader_committees", pd.DataFrame(rows, columns=["leader_id", "committee_id"]))

    cards["committee_id"] = cards["card_committee"].map(committee_ids).astype("Int64")
    # A display order that is not a number stops the load.
    cards["display_order"] = pd.to_numeric(cards["display_order"]).fillna(0).astype(int)
    insert_rows(
        cur, "key_accomplices", cards[["donor_id", "sign", "subtitle", "body_text", "committee_id", "display_order"]]
    )
