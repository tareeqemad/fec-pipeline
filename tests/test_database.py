"""Tests of the database stage: addresses, offices, leadership, names."""

import re

import numpy as np
import pandas as pd
import pytest

from fec.common import SCHEMA_SQL
from fec.database import tables
from fec.database.display_names import cased_name
from fec.database.tables import (
    load_addresses,
    load_donor_links,
    load_employers,
    offices_under_reviewed_names,
    publishable_offices,
)
from tests.rule_rows import company_names


def _schema_unique_columns() -> tuple[str, ...]:
    """Return the UNIQUE columns of donor_employments in the schema."""
    text = SCHEMA_SQL.read_text(encoding="utf-8")
    table = re.search(r"CREATE TABLE donor_employments \((.*?)\n\);", text, re.S).group(1)
    columns = re.search(r"UNIQUE NULLS NOT DISTINCT \(([^)]*)\)", table).group(1)
    return tuple(column.strip() for column in columns.split(","))


class FakeDatabase:
    """Tables as lists of rows, with serial IDs."""

    def __init__(self):
        """Start with no tables."""
        self.tables: dict[str, list[dict]] = {}

    def insert(self, sql, rows):
        """Record inserted rows and return their IDs."""
        table, columns = re.search(r"INSERT INTO (\w+) \(([^)]*)\)", sql, re.S).groups()
        columns = [column.strip() for column in columns.split(",")]
        stored = self.tables.setdefault(table, [])
        first_new = len(stored)
        stored.extend(dict(zip(columns, row)) for row in rows)
        if table == "donor_employments":
            keys = [tuple(row.get(column) for column in _schema_unique_columns()) for row in stored]
            assert len(keys) == len(set(keys))
        returning = re.search(r"RETURNING (.*)", " ".join(sql.split()))
        if not returning:
            return None
        returned = returning.group(1).split(", ")
        return [
            tuple(row.get(column, serial) for column in returned)
            for serial, row in enumerate(stored[first_new:], first_new + 1)
        ]


@pytest.fixture
def db(monkeypatch):
    """Replace the database inserts with a fake database."""
    fake = FakeDatabase()
    monkeypatch.setattr(tables, "execute_values", lambda _cur, sql, rows, **_kw: fake.insert(sql, rows))
    return fake


def _filing(sub_id, date, employer, occupation, status, previous=None):
    """Return one cleaned filing for the employment loads."""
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
    filings = pd.DataFrame([_filing("1", "2022-03-03", np.nan, "ATTORNEY", "self_employed")])

    address_ids = load_addresses(db, filings, [])

    assert [tuple(row.values()) for row in db.tables["addresses"]] == [
        ("1 HOME ST", None, "SOMEWHERE", "CA", "94104", 37.1, -122.1)
    ]
    assert address_ids == {("1 HOME ST", None, "SOMEWHERE", "CA", "94104"): 1}
    assert filings["address_id"].tolist() == [1]


def _load(db, filings):
    """Run the employer and employment loads; return employment rows."""
    frame = pd.DataFrame(filings).assign(donor_id=1, address_id=1, occupation_category_id=1)
    load_employers(db, frame, [], {})
    load_donor_links(db, frame)
    rows = db.tables["donor_employments"]
    return {sub_id: rows[serial - 1] for sub_id, serial in zip(frame["sub_id"], frame["donor_employment_id"])}


def test_statuses_sharing_a_null_employer_keep_their_own_rows(db):
    """ABELSON: 15 SELF-EMPLOYED ATTORNEY filings, then one RETIRED ATTORNEY filing."""
    linked = _load(
        db,
        [
            _filing("1", "2022-03-03", np.nan, "ATTORNEY", "self_employed"),
            _filing("2", "2024-10-24", np.nan, "ATTORNEY", "self_employed"),
            _filing("3", "2026-04-07", np.nan, "ATTORNEY", "retired"),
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
            _filing("1", "2022-02-02", np.nan, "RETIRED", "retired"),
            _filing("2", "2022-09-28", np.nan, "RETIRED", "retired"),
            _filing("3", "2026-05-03", np.nan, "RETIRED", "retired", previous="CLINIC"),
        ],
    )

    assert db.tables["employers"] == [{"name": "CLINIC", "address_id": None}]
    assert len(db.tables["donor_employments"]) == 2
    assert linked["1"]["previous_employer_id"] is None
    assert linked["2"] is linked["1"]
    assert linked["3"]["previous_employer_id"] == 1


def _office(name, street, primary):
    """Return one company office row."""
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


def test_leadership_rows_name_donors_by_id_and_stop_on_an_unknown_key(db, tmp_path, monkeypatch):
    header = "donor_key,committee,is_leader,is_key_accomplice,first_name,last_name"
    header += ",sign,subtitle,body_text,image_path,display_order\n"
    rows = "D1,AIPAC,true,false,Jane,Doe,,,,jane.png,\nD1,AIEF,TRUE,False,Jane,Doe,,,,jane.png,\n"
    rows += ",,false,true,Richard,Roe,Ace Hearts,Banker,text,,3\n"
    (tmp_path / "leadership.csv").write_text(header + rows, encoding="utf-8")
    monkeypatch.setattr(tables, "REFERENCE_DIR", tmp_path)

    tables.load_leadership(None, {"D1": 7}, {"AIPAC": 1, "AIEF": 2})

    loaded = [
        (row["donor_id"], row["committee_id"], row["is_leader"], row["is_key_accomplice"], row["last_name"])
        for row in db.tables["leadership"]
    ]
    assert loaded == [(7, 1, True, False, "Doe"), (7, 2, True, False, "Doe"), (None, None, False, True, "Roe")]
    assert [row["display_order"] for row in db.tables["leadership"]] == [None, None, 3]
    with pytest.raises(ValueError, match=r"donor keys the cleaned file lacks, for \['Jane Doe', 'Jane Doe'\]"):
        tables.load_leadership(None, {"D2": 7}, {"AIPAC": 1, "AIEF": 2})
    with pytest.raises(ValueError, match=r"unknown committees \['AIEF'\]"):
        tables.load_leadership(None, {"D1": 7}, {"AIPAC": 1})

    (tmp_path / "leadership.csv").write_text(header + rows.replace("false,true", "yes,true"), encoding="utf-8")
    with pytest.raises(ValueError, match=r"is_leader that is not true or false, for \['Richard Roe'\]"):
        tables.load_leadership(None, {"D1": 7}, {"AIPAC": 1, "AIEF": 2})
    (tmp_path / "leadership.csv").write_text(header + rows.replace("false,true", "false,"), encoding="utf-8")
    with pytest.raises(ValueError, match=r"is_key_accomplice that is not true or false, for \['Richard Roe'\]"):
        tables.load_leadership(None, {"D1": 7}, {"AIPAC": 1, "AIEF": 2})
    (tmp_path / "leadership.csv").write_text(header + rows.replace("false,true", "false,false"), encoding="utf-8")
    with pytest.raises(ValueError, match=r"neither leader nor key accomplice, for \['Richard Roe'\]"):
        tables.load_leadership(None, {"D1": 7}, {"AIPAC": 1, "AIEF": 2})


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


def test_each_name_a_donor_filed_under_is_one_row_with_its_filings(db):
    df = pd.DataFrame(
        {
            "donor_id": [1, 1, 1, 2],
            "contributor_name_filed": ["TARR, HAL", "TARR, HAL", "TARR, HALLEY", "TARR, HAL"],
        }
    )
    tables.load_name_forms(None, df)
    assert db.tables["donor_name_forms"] == [
        {"donor_id": 1, "name_form": "TARR, HAL", "filings": 2},
        {"donor_id": 1, "name_form": "TARR, HALLEY", "filings": 1},
        {"donor_id": 2, "name_form": "TARR, HAL", "filings": 1},
    ]
