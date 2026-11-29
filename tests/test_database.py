"""Tests of the database stage: addresses, employments and the load transaction."""

import re

import numpy as np
import pandas as pd
import pytest

from fec.common.settings import SCHEMA_SQL
from fec.database import addresses, employments
from fec.database.addresses import load_addresses
from fec.database.connection import load_transaction
from fec.database.display_names import cased_name
from fec.database.employments import load_employers, load_employments
from fec.database.offices import offices_under_reviewed_names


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
    for module in (addresses, employments):
        monkeypatch.setattr(module, "execute_values", lambda _cur, sql, rows, **_kw: fake.insert(sql, rows))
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
    frame = pd.DataFrame(filings).assign(donor_id=1, occupation_category_id=1, address_id=17)
    load_employers(db, frame)
    load_employments(db, frame, [], {})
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
    assert linked["1"]["address_id"] == 17  # self-employed: reported address
    assert linked["3"]["address_id"] is None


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


def test_offices_of_a_joined_spelling_go_under_the_reviewed_name():
    # GOOGLE LLC is a reviewed spelling of GOOGLE (data/rules/employer_name_rules.csv).
    locations = pd.DataFrame(
        [
            _office("GOOGLE LLC", "111 8TH AVE", "True"),
            _office("GOOGLE LLC", "", "True"),
            _office("GOOGLE", "76 9TH AVE", "True"),
            _office("GOOGLE", "111 8TH AVE", "False"),
            _office("ZORVAL TRADING", "", "True"),
        ]
    )
    offices = offices_under_reviewed_names(locations)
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
    offices = offices_under_reviewed_names(locations)
    assert list(offices["employer_name"]) == ["GOOGLE", "GOOGLE"]
    assert list(offices["is_primary"]) == ["True", "False"]


class Connection:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def test_a_late_failure_rolls_back_the_drop_too():
    conn = Connection()
    with pytest.raises(ValueError), load_transaction(conn):
        # the old tables are already dropped inside the transaction when a later step fails
        raise ValueError("bad row")
    assert conn.commits == 0 and conn.rollbacks == 1


def test_a_finished_load_is_committed():
    conn = Connection()
    with load_transaction(conn):
        pass
    assert conn.commits == 1 and conn.rollbacks == 0


def test_roster_people_are_read_as_rows_shaped_like_filings(tmp_path, monkeypatch):
    from fec.database import rosters

    leaders = "donor_key,create_if_missing,leader_name,leader_street_1,leader_street_2,leader_city,leader_state"
    leaders += ",leader_zip,leader_employer,leader_occupation,committee_ids,address_lat,address_lng,image_path\n"
    leaders += 'known,false,"DOE, JANE",1 MAIN ST,,AUSTIN,TX,78701,ACME INC,ATTORNEY,{AIPAC},30.1,-97.7,jane.png\n'
    leaders += 'new,true,"ROE, RICHARD",2 OAK AVE,,AUSTIN,TX,78702,ACME INC,ATTORNEY,,,,\n'
    cards = "donor_key,create_if_missing,accomplice_name,accomplice_first_name,accomplice_last_name"
    cards += ",accomplice_street_1,accomplice_street_2,accomplice_city,accomplice_state,accomplice_zip"
    cards += ",accomplice_employer,accomplice_occupation,sign,subtitle,body_text,image_path,committee_id"
    cards += ",display_order,address_lat,address_lng\n"
    cards += "new,true,Richard Roe,Richard,Roe,2 OAK AVE,,AUSTIN,TX,78702,OTHER LLC,BANKER,,,text,,AIPAC,3,,\n"
    (tmp_path / "leaders.csv").write_text(leaders, encoding="utf-8")
    (tmp_path / "key_accomplices.csv").write_text(cards, encoding="utf-8")
    monkeypatch.setattr(rosters, "REFERENCE_DIR", tmp_path)
    monkeypatch.setattr(rosters, "resolve_donor_key", lambda key: key)
    filings = pd.DataFrame({"donor_key": ["known"], "entity_type": ["INDIVIDUAL"]})

    people = rosters.read_roster_people(filings)

    jane, richard, richard_card = people.to_dict("records")
    assert (jane["contributor_first_name"], jane["contributor_last_name"]) == ("JANE", "DOE")
    assert (jane["latitude"], jane["contributor_zip"], jane["image_path"]) == (30.1, "78701", "jane.png")
    assert pd.isna(jane["employer_status"])  # the filings already give her job
    assert (richard["contributor_employer"], richard["employer_status"]) == ("ACME INC", "active")
    assert richard["occupation_category"] == "LEGAL"
    assert pd.isna(richard_card["employer_status"])  # one job per person: the first roster's
    assert (richard_card["contributor_first_name"], richard_card["card_committee"]) == ("RICHARD", "AIPAC")

    filings = pd.DataFrame({"donor_key": ["other"], "entity_type": ["INDIVIDUAL"]})
    with pytest.raises(ValueError, match=r"Unknown donor_key for .*DOE, JANE"):
        rosters.read_roster_people(filings)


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
        ("DSCC", "DSCC (Democratic Senatorial Campaign Committee)"),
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
