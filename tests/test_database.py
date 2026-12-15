"""Tests of the database stage: addresses, employments, offices, rosters and stored names."""

import re

import numpy as np
import pandas as pd
import pytest

from fec.common.settings import SCHEMA_SQL
from fec.database import filing_tables
from fec.database.display_names import cased_name
from fec.database.filing_tables import load_addresses, load_employers, load_employments
from fec.database.offices import offices_under_reviewed_names, publishable_offices
from tests.rule_rows import company_names, work


def _schema_unique_columns() -> tuple[str, ...]:
    text = SCHEMA_SQL.read_text(encoding="utf-8")
    table = re.search(r"CREATE TABLE donor_employments \((.*?)\n\);", text, re.S).group(1)
    columns = re.search(r"UNIQUE NULLS NOT DISTINCT \(([^)]*)\)", table).group(1)
    return tuple(column.strip() for column in columns.split(","))


class FakeDatabase:
    """Tables as lists of rows; a returned column that was never inserted is the row's serial ID."""

    def __init__(self):
        self.tables: dict[str, list[dict]] = {}

    def insert(self, sql, rows):
        table, columns = re.search(r"INSERT INTO (\w+) \(([^)]*)\)", sql, re.S).groups()
        columns = [column.strip() for column in columns.split(",")]
        stored = self.tables.setdefault(table, [])
        first_new = len(stored)
        stored.extend(dict(zip(columns, row)) for row in rows)
        if table == "donor_employments":  # the UNIQUE NULLS NOT DISTINCT key of schema.sql
            keys = [tuple(row[column] for column in _schema_unique_columns()) for row in stored]
            assert len(keys) == len(set(keys))
        returning = re.search(r"RETURNING (.*)", " ".join(sql.split()))
        if not returning:
            return None
        returned = re.sub(r"COALESCE\((\w+), ''\)", r"\1 or ''", returning.group(1)).split(", ")
        return [
            tuple(self._read(row, serial, column) for column in returned)
            for serial, row in enumerate(stored[first_new:], first_new + 1)
        ]

    @staticmethod
    def _read(row, serial, column):
        if column.endswith(" or ''"):
            return row[column.removesuffix(" or ''")] or ""
        return row.get(column, serial)


@pytest.fixture
def db(monkeypatch):
    fake = FakeDatabase()
    monkeypatch.setattr(filing_tables, "execute_values", lambda _cur, sql, rows, **_kw: fake.insert(sql, rows))
    return fake


def _filing(sub_id, date, employer, occupation, status, previous=None):
    return {
        "sub_id": sub_id,
        "entity_type": "INDIVIDUAL",
        "donor_key": "D1",
        "contributor_employer": employer,
        "contributor_occupation": occupation,
        "occupation_category": "LEGAL",
        "employer_status": status,
        "previous_employer": previous if previous is not None else np.nan,
        "contribution_receipt_date": date,
        "contributor_street_1": "1 HOME ST",
        "contributor_street_2": np.nan,
        "contributor_city": "SOMEWHERE",
        "contributor_state": "CA",
        "contributor_zip": "94104",
        "latitude": 37.1,
        "longitude": -122.1,
    }


def test_donor_path_values_are_unchanged(db):
    filings = pd.DataFrame([_filing("1", "2022-03-03", "SELF-EMPLOYED", "ATTORNEY", "self_employed")])

    address_ids = load_addresses(db, filings, [])

    assert [tuple(row.values()) for row in db.tables["addresses"]] == [
        ("1 HOME ST", None, "SOMEWHERE", "CA", "94104", 37.1, -122.1)
    ]
    assert address_ids == {("1 HOME ST", "", "SOMEWHERE", "CA", "94104"): 1}
    assert filings["address_id"].tolist() == [1]


def _load(db, filings):
    """Run the employer and employment loads and return each filing's employment row."""
    frame = pd.DataFrame(filings).assign(donor_id=1, occupation_category_id=1)
    load_employers(db, frame)
    load_employments(db, frame)
    rows = db.tables["donor_employments"]
    return {sub_id: rows[serial - 1] for sub_id, serial in zip(frame["sub_id"], frame["donor_employment_id"])}


def test_statuses_sharing_a_null_employer_keep_their_own_rows(db):
    """ABELSON: 15 SELF-EMPLOYED ATTORNEY filings, then one RETIRED ATTORNEY filing."""
    linked = _load(
        db,
        [
            _filing("1", "2022-03-03", "SELF-EMPLOYED", "ATTORNEY", "self_employed"),
            _filing("2", "2024-10-24", "SELF-EMPLOYED", "ATTORNEY", "self_employed"),
            _filing("3", "2026-04-07", "RETIRED", "ATTORNEY", "retired"),
        ],
    )

    assert len(db.tables["donor_employments"]) == 2
    assert linked["1"]["employer_status"] == "self_employed"
    assert linked["2"]["employer_status"] == "self_employed"
    assert linked["3"]["employer_status"] == "retired"
    assert linked["1"] is linked["2"]


def test_each_retired_filing_keeps_its_own_previous_employer(db):
    """MARGOLIN, RUTH: retired in 2022; named her clinic in 2026."""
    linked = _load(
        db,
        [
            _filing("1", "2022-02-02", "RETIRED", "RETIRED", "retired"),
            _filing("2", "2022-09-28", "RETIRED", "RETIRED", "retired"),
            _filing("3", "2026-05-03", "RETIRED", "RETIRED", "retired", previous="CLINIC"),
        ],
    )

    assert db.tables["employers"] == [{"name": "CLINIC"}]
    assert len(db.tables["donor_employments"]) == 2
    assert linked["1"]["previous_employer_id"] is None
    assert linked["2"] is linked["1"]
    assert linked["3"]["previous_employer_id"] == 1


def _office(name, street, primary):
    return {
        "employer_name": name,
        "employer_address": street,
        "employer_city": "NEW YORK" if street else "",
        "employer_state": "NY" if street else "",
        "employer_zip": "",
        "is_primary": primary,
    }


# GOOGLE LLC and GOOGLE INC are reviewed spellings of GOOGLE.
GOOGLE_SPELLINGS = (("GOOGLE LLC", "GOOGLE", "spelling"), ("GOOGLE INC", "GOOGLE", "spelling"))


def test_offices_of_a_joined_spelling_go_under_the_reviewed_name():
    locations = pd.DataFrame(
        [
            _office("GOOGLE LLC", "111 8TH AVE", "True"),
            _office("GOOGLE LLC", "", "True"),
            _office("GOOGLE", "76 9TH AVE", "True"),
            _office("GOOGLE", "111 8TH AVE", "False"),
            _office("ZORVAL TRADING", "", "True"),
        ]
    )
    offices = offices_under_reviewed_names(locations, company_names(*GOOGLE_SPELLINGS))
    google = offices[offices["employer_name"].eq("GOOGLE")]
    # GOOGLE's own rows stay; the joined spelling adds no empty row and no address GOOGLE already has.
    assert list(zip(google["employer_address"], google["is_primary"])) == [
        ("76 9TH AVE", "True"),
        ("111 8TH AVE", "False"),
    ]
    assert list(offices.loc[offices["employer_name"].eq("ZORVAL TRADING"), "is_primary"]) == ["True"]


def test_a_joined_spelling_keeps_its_primary_office_when_the_company_has_none():
    locations = pd.DataFrame(
        [_office("GOOGLE LLC", "111 8TH AVE", "True"), _office("GOOGLE INC", "76 9TH AVE", "True")]
    )
    offices = offices_under_reviewed_names(locations, company_names(*GOOGLE_SPELLINGS))
    assert list(offices["employer_name"]) == ["GOOGLE", "GOOGLE"]
    assert list(offices["is_primary"]) == ["True", "False"]


def test_roster_people_the_filings_do_not_know_are_read_as_rows_shaped_like_filings(tmp_path, monkeypatch):
    from fec.cleaning import rosters

    leaders = "donor_key,create_if_missing,leader_name,leader_street_1,leader_street_2,leader_city,leader_state"
    leaders += ",leader_zip,leader_employer,leader_occupation,committee_ids,address_lat,address_lng,image_path\n"
    leaders += 'known,false,"DOE, JANE",1 MAIN ST,,AUSTIN,TX,78701,ACME INC,ATTORNEY,{AIPAC},30.1,-97.7,jane.png\n'
    leaders += 'new,true,"ROE, RICHARD",2 OAK AVE STE 5,,AUSTIN,TX,78702,ACME INC,ATTORNEY,,,,\n'
    cards = "donor_key,create_if_missing,accomplice_name,accomplice_first_name,accomplice_last_name"
    cards += ",accomplice_street_1,accomplice_street_2,accomplice_city,accomplice_state,accomplice_zip"
    cards += ",accomplice_employer,accomplice_occupation,sign,subtitle,body_text,image_path,committee_id"
    cards += ",display_order,address_lat,address_lng\n"
    cards += "new,true,Richard Roe,Richard,Roe,2 OAK AVE,,AUSTIN,TX,78702,OTHER LLC,BANKER,,,text,,AIPAC,3,,\n"
    (tmp_path / "leaders.csv").write_text(leaders, encoding="utf-8")
    (tmp_path / "key_accomplices.csv").write_text(cards, encoding="utf-8")
    monkeypatch.setattr(rosters, "REFERENCE_DIR", tmp_path)

    people = rosters.read_rosters({"known"}, {})
    assert people["card_committee"].tolist() == ["", "", "AIPAC"]
    rows = rosters.new_donor_rows(
        people, {"known"}, work(("ACME INC", "ACME", "spelling"), categories={"ATTORNEY": "LEGAL"})
    )

    # Jane files: the roster adds no row for her. Richard's first roster row gives his job, read like a filing's.
    [richard] = rows.to_dict("records")
    assert (richard["contributor_first_name"], richard["contributor_last_name"]) == ("RICHARD", "ROE")
    assert (richard["contributor_employer"], richard["employer_status"]) == ("ACME", "active")
    assert richard["occupation_category"] == "LEGAL"
    assert (richard["contributor_street_1"], richard["contributor_street_2"]) == ("2 OAK AVE", "STE 5")

    with pytest.raises(ValueError, match=r"Unknown donor_key for .*DOE, JANE"):
        rosters.read_rosters({"other"}, {})
    with pytest.raises(ValueError, match=r"ROE, RICHARD.*file as donors"):
        rosters.read_rosters({"known", "new"}, {})


def test_only_the_publishable_primary_office_is_kept_in_the_standard_form():
    offices = pd.DataFrame(
        [
            {**_office("ACME", "848 BRICKELL AVE PH1", "True"), "address_trust": "verified"},
            {**_office("ACME", "1 OTHER ST", "False"), "address_trust": "verified"},
            {**_office("HIDDEN", "2 SECRET ST", "True"), "address_trust": "uncorroborated"},
        ]
    ).assign(employer_latitude="", employer_longitude="")
    [acme] = publishable_offices(offices)
    assert acme["employer_name"] == "ACME"
    assert acme["address"] == ("848 BRICKELL AVE", "# PH1", "NEW YORK", "NY", None)


@pytest.mark.parametrize(
    ("filed", "stored"),
    [
        ("HAIM", "Haim"),
        ("SABAN", "Saban"),
        ("LYNN", "Lynn"),
        ("MCDONALD", "McDonald"),
        ("O'BRIEN", "O'Brien"),
        ("SMITH-JONES", "Smith-Jones"),
        ("ACTBLUE", "ActBlue"),
        ("FRIENDS OF JOHN SMITH", "Friends of John Smith"),
        ("KRAFT GROUP LLC", "Kraft Group LLC"),
        ("DEMOCRATIC MAJORITY FOR ISRAEL PAC", "Democratic Majority for Israel PAC"),
        ("SMITH JR", "Smith Jr"),
        ("DSCC", "DSCC"),
        ("JW MARRIOTT", "JW Marriott"),
        ("1 PLAZA PLZ STE 5", "1 Plaza Plz Ste 5"),
        ("1023 31ST ST NW STE 530", "1023 31st St NW Ste 530"),
        ("PO BOX 441146", "PO Box 441146"),
        ("APT 4B", "Apt 4B"),
        ("WHATSAPP LLC", "WhatsApp LLC"),
        ("GOLDMAN SACHS & CO", "Goldman Sachs & Co"),
        ("N/A", "N/A"),
        ("REAL ESTATE INVESTOR", "Real Estate Investor"),
        ("CEO", "CEO"),
        ("LOS ANGELES", "Los Angeles"),
        ("EXECUTIVE / C-SUITE", "Executive / C-Suite"),
        ("ST LOUIS", "St Louis"),
        ("WINSTON-SALEM", "Winston-Salem"),
        ("SELF-EMPLOYED", "Self-Employed"),
        ("MACARTHUR BLVD", "MacArthur Blvd"),
        ("MACON", "Macon"),
        ("MACHINIST", "Machinist"),
        ("MCDONALD", "McDonald"),
        ("VP, SALES", "VP, Sales"),
        ("IT CONSULTANT", "IT Consultant"),
        ("SR. PROPERTY MGR", "Sr. Property Mgr"),
        ("MD (RETIRED)", "MD (Retired)"),
    ],
)
def test_names_are_stored_in_normal_capitals(filed, stored):
    assert cased_name(filed) == stored


def test_an_empty_name_is_left_alone():
    assert cased_name(None) is None
    assert cased_name("") == ""
