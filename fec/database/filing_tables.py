"""Load the tables the filings fill: donors, companies, addresses, employments and contributions.

The loaders are in the order pipeline.py calls them. Each one adds the IDs it created to df as a new column,
which the next one reads.
"""

from typing import Any

import pandas as pd
from psycopg2.extras import execute_values

from fec.cleaning.work.employer_status import current_employer_name, referenced_employers
from fec.database.offices import choose_office, office_address, workplaces_by_company

ADDRESS_COLUMNS = [
    "contributor_street_1",
    "contributor_street_2",
    "contributor_city",
    "contributor_state",
    "contributor_zip",
]

# Stored as previous_self_employed, never as a company in employers.
PREVIOUS_SELF_EMPLOYED = "SELF-EMPLOYED"

# The df columns of the UNIQUE key of donor_employments in schema.sql, in the order they are read back.
EMPLOYMENT_KEY = [
    "donor_id",
    "employer_id",
    "contributor_occupation",
    "employer_status",
    "previous_employer_id",
    "previous_self_employed",
    "occupation_category_id",
]


def missing_as_none(frame: pd.DataFrame) -> pd.DataFrame:
    """Return the frame with Python values, None where a value is missing."""
    return frame.astype(object).where(frame.notna(), None)


def to_rows(frame: pd.DataFrame) -> list[tuple]:
    """Return the frame's rows as tuples ready to insert, None where a value is missing."""
    return list(missing_as_none(frame).itertuples(index=False, name=None))


def load_donors(cur: Any, df: pd.DataFrame) -> None:
    """Load each donor as named on their latest filing and add donor_id to df."""
    latest = df.sort_values("contribution_receipt_date", ascending=False).drop_duplicates("donor_key")
    latest = latest.sort_values("donor_key")
    # A committee or organization has only a full name; it is stored as the last name.
    unnamed = latest["contributor_last_name"].isna() & latest["entity_type"].ne("INDIVIDUAL")
    latest.loc[unnamed, "contributor_last_name"] = latest["contributor_name"]
    columns = ["donor_key", "entity_type", "contributor_first_name", "contributor_last_name", "identity_status"]
    donor_ids = execute_values(
        cur,
        """
        INSERT INTO donors (donor_key, entity_type, first_name, last_name, identity_status) VALUES %s
        RETURNING donor_key, donor_id
        """,
        to_rows(latest[columns]),
        page_size=5000,
        fetch=True,
    )
    df["donor_id"] = df["donor_key"].map(dict(donor_ids))


def load_employers(cur: Any, df: pd.DataFrame) -> dict:
    """Load the companies, add each filing's employer columns to df and return the company IDs by name.

    The columns are employer_id, previous_employer_id and previous_self_employed.
    """
    names = sorted(referenced_employers(df))
    sql = "INSERT INTO employers (name) VALUES %s RETURNING name, employer_id"
    employer_ids = dict(execute_values(cur, sql, [(name,) for name in names], page_size=5000, fetch=True))

    current_names = [
        current_employer_name(status, employer)
        for status, employer in zip(df["employer_status"], df["contributor_employer"], strict=True)
    ]
    df["employer_id"] = pd.Series(current_names, index=df.index).map(employer_ids).astype("Int64")
    # The quality gates allow a previous employer only on a retired filing.
    # The column is text even when it is empty and was read as numbers.
    previous_names = df["previous_employer"].astype("str").str.strip()
    df["previous_employer_id"] = previous_names.map(employer_ids).astype("Int64")
    df["previous_self_employed"] = previous_names.str.upper().eq(PREVIOUS_SELF_EMPLOYED)
    return employer_ids


def address_key(parts: tuple) -> tuple:
    """Return street_1, street_2, city, state and zip code with '' for a missing part; address IDs use this key."""
    return tuple(part or "" for part in parts)


def load_addresses(cur: Any, df: pd.DataFrame, offices: list[dict]) -> dict:
    """Load each donor and office address once, add address_id to df and return the IDs by address key."""
    columns = [*ADDRESS_COLUMNS, "latitude", "longitude"]
    donor_addresses = df.drop_duplicates(columns).sort_values(ADDRESS_COLUMNS, kind="stable")
    from_filings = donor_addresses["sub_id"].notna()
    office_addresses = [(*office_address(office), office["latitude"], office["longitude"]) for office in offices]
    # An address keeps the first coordinates found for it: a filing's, then a company office's, then a roster's.
    in_order = [
        *to_rows(donor_addresses.loc[from_filings, columns]),
        *office_addresses,
        *to_rows(donor_addresses.loc[~from_filings, columns]),
    ]
    rows = {}
    for row in in_order:
        # Item 5 is the latitude.
        if address_key(row[:5]) not in rows or rows[address_key(row[:5])][5] is None:
            rows[address_key(row[:5])] = row

    inserted = execute_values(
        cur,
        """
        INSERT INTO addresses (street_1, street_2, city, state_code, zip_code, latitude, longitude) VALUES %s
        RETURNING address_id, COALESCE(street_1, ''), COALESCE(street_2, ''), COALESCE(city, ''),
                  COALESCE(state_code, ''), COALESCE(zip_code, '')
        """,
        list(rows.values()),
        page_size=5000,
        template="(%s, %s, %s, %s, %s, %s::float8, %s::float8)",
        fetch=True,
    )
    address_ids = {tuple(row[1:]): row[0] for row in inserted}
    df["address_id"] = [address_ids[address_key(parts)] for parts in to_rows(df[ADDRESS_COLUMNS])]
    return address_ids


def load_donor_addresses(cur: Any, df: pd.DataFrame) -> None:
    """Link each donor to each address they filed from and add donor_address_id to df."""
    columns = ["donor_key", *ADDRESS_COLUMNS]
    donor_addresses = df.drop_duplicates(columns).sort_values(columns)
    inserted = execute_values(
        cur,
        "INSERT INTO donor_addresses (donor_id, address_id) VALUES %s RETURNING donor_address_id, donor_id, address_id",
        to_rows(donor_addresses[["donor_id", "address_id"]]),
        page_size=5000,
        fetch=True,
    )
    donor_address_ids = {tuple(row[1:]): row[0] for row in inserted}
    df["donor_address_id"] = [donor_address_ids[link] for link in zip(df["donor_id"], df["address_id"], strict=True)]


def load_employments(cur: Any, df: pd.DataFrame, offices: list[dict], address_ids: dict) -> None:
    """Load each donor's distinct employments with a workplace address and add donor_employment_id to df."""
    # A roster person whose job the filings already give has no employer status of their own.
    individuals = df[df["entity_type"].eq("INDIVIDUAL") & df["employer_status"].notna()]
    # The workplace comes from the latest filing that reports the employment.
    latest = individuals.sort_values("contribution_receipt_date", ascending=False).drop_duplicates(EMPLOYMENT_KEY)
    workplaces = workplaces_by_company(offices)
    rows = []
    for filing in missing_as_none(latest).to_dict("records"):
        workplace_address_id = _find_workplace_address_id(filing, workplaces, address_ids)
        key = [filing[column] for column in EMPLOYMENT_KEY]
        rows.append((*key, workplace_address_id))

    inserted = execute_values(
        cur,
        """
        INSERT INTO donor_employments (
            donor_id, employer_id, occupation, employer_status, previous_employer_id,
            previous_self_employed, occupation_category_id, address_id
        ) VALUES %s
        RETURNING donor_employment_id, donor_id, employer_id, occupation, employer_status, previous_employer_id,
                  previous_self_employed, occupation_category_id
        """,
        rows,
        page_size=5000,
        fetch=True,
    )
    employment_ids = {tuple(row[1:]): row[0] for row in inserted}
    # Committees and organizations have no employment.
    filing_ids = [employment_ids.get(key) for key in to_rows(df[EMPLOYMENT_KEY])]
    df["donor_employment_id"] = pd.array(filing_ids, dtype="Int64")


def _find_workplace_address_id(filing: dict, workplaces: dict, address_ids: dict) -> int | None:
    status = filing["employer_status"]
    if status == "self_employed":
        # A self-employed donor works at the address on the filing, when it has one.
        has_address = any(filing[column] for column in ADDRESS_COLUMNS)
        return filing["address_id"] if has_address else None
    if status == "active":
        company = filing["contributor_employer"].strip()
    elif status == "retired" and filing["previous_employer_id"] is not None:
        company = filing["previous_employer"].strip()
    else:
        return None

    office = choose_office(
        workplaces.get(company, []),
        filing["contributor_zip"] or "",
        filing["contributor_state"] or "",
        filing["contributor_city"] or "",
    )
    if office is None:
        return None
    return address_ids[address_key(office_address(office))]


def load_contributions(cur: Any, df: pd.DataFrame) -> None:
    """Load every filing with the IDs of its donor, committee, donor address and employment."""
    rows = df[
        [
            "sub_id",
            "transaction_id",
            "donor_id",
            "committee_id",
            "donor_address_id",
            "donor_employment_id",
            "contribution_receipt_amount",
        ]
    ].copy()
    rows["receipt_date"] = pd.to_datetime(df["contribution_receipt_date"]).dt.date
    rows["election_cycle"] = pd.to_numeric(df["two_year_transaction_period"]).astype(int)
    execute_values(
        cur,
        """
        INSERT INTO contributions (
            sub_id, transaction_id, donor_id, committee_id, donor_address_id,
            donor_employment_id, amount, receipt_date, election_cycle
        ) VALUES %s
        """,
        to_rows(rows),
        page_size=5000,
    )


def link_employer_offices(cur: Any, offices: list[dict], employer_ids: dict, address_ids: dict) -> None:
    """Give each company the address of its primary office, then delete the office addresses nothing uses."""
    rows = [
        (employer_ids[office["employer_name"]], address_ids[address_key(office_address(office))])
        for office in offices
        if office["is_primary"]
    ]
    execute_values(
        cur,
        """
        UPDATE employers e
        SET address_id = v.address_id
        FROM (VALUES %s) AS v(employer_id, address_id)
        WHERE e.employer_id = v.employer_id
        """,
        rows,
        template="(%s::int, %s::int)",
        page_size=5000,
    )
    cur.execute("""
        DELETE FROM addresses a
        WHERE NOT EXISTS (SELECT 1 FROM donor_addresses d WHERE d.address_id = a.address_id)
          AND NOT EXISTS (SELECT 1 FROM employers e WHERE e.address_id = a.address_id)
          AND NOT EXISTS (SELECT 1 FROM donor_employments de WHERE de.address_id = a.address_id)
    """)
