"""Check receipt details, unresolved names and reset scope."""

import re
import sqlite3
from contextlib import closing
from unittest.mock import MagicMock

import pandas as pd
import pytest

from fec import common, paths
from fec.database import load, tables
from fec.match import keys


def test_held_groups_never_take_the_latest_name(monkeypatch):
    df = pd.DataFrame(
        {
            "sub_id": ["1", "2", "3"],
            "contribution_receipt_date": ["2024-01-01"] * 3,
            "donor_key": ["x", "x", "y"],
            "entity_type": ["INDIVIDUAL"] * 3,
            "identity_status": ["held", "held", "confirmed"],
            "joint_unallocated": [False, False, False],
            "contributor_first_name": ["A", "B", "C"],
            "contributor_last_name": ["D", "E", "F"],
        }
    )
    write = MagicMock()
    monkeypatch.setattr(tables, "insert_rows", write)
    tables.load_donors(None, df)
    names = write.call_args.args[2].set_index("donor_key")[["first_name", "last_name"]]
    assert names.loc["x"].isna().all()
    assert names.loc["y"].tolist() == ["C", "F"]


@pytest.mark.parametrize("index", [3, 4, 8, 10, 11, 12, 13, 14])
def test_wrong_details_for_same_donor_stop_load(index):
    df = pd.DataFrame(
        {
            "sub_id": ["1", "2"],
            "donor_key": ["x", "x"],
            "entity_type": ["INDIVIDUAL"] * 2,
            "identity_status": ["confirmed"] * 2,
            "joint_unallocated": [False, False],
            "contributor_street_1": ["1 ELM ST", "2 MAIN ST"],
            "contributor_street_2": [None, "UNIT 3"],
            "contributor_city": ["BOSTON"] * 2,
            "contributor_state": ["MA"] * 2,
            "contributor_zip": ["02110"] * 2,
            "latitude": [42.0, None],
            "longitude": [-71.0, None],
            "contributor_employer": ["ACME", None],
            "contributor_occupation": ["LAWYER", None],
            "occupation_category": ["LEGAL", None],
            "employer_status": [None, "retired"],
            "previous_employer": [None, "ACME"],
        }
    )
    rows = [
        [
            1,
            "confirmed",
            "INDIVIDUAL",
            "1 Elm St",
            None,
            "Boston",
            "MA",
            "02110",
            42.0,
            -71.0,
            "Acme",
            "Lawyer",
            "Legal",
            None,
            None,
            False,
        ],
        [
            2,
            "confirmed",
            "INDIVIDUAL",
            "2 Main St",
            "Unit 3",
            "Boston",
            "MA",
            "02110",
            None,
            None,
            None,
            None,
            None,
            "retired",
            "Acme",
            False,
        ],
    ]
    cursor = MagicMock()
    cursor.__iter__.return_value = rows
    load.check_loaded_details(cursor, df)
    rows[0][index] = rows[1][index]
    with pytest.raises(RuntimeError, match="sub_id 1"):
        load.check_loaded_details(cursor, df)


def test_reset_rejects_unrelated_tables_even_when_owner_matches():
    cursor = MagicMock()
    cursor.fetchone.return_value = (load.DATABASE_OWNER,)
    cursor.fetchall.return_value = [("other", "TABLE", load.DATABASE_OWNER)]
    with pytest.raises(RuntimeError, match="Unexpected public objects"):
        load.reset_schema(cursor)
    assert all("DROP " not in call.args[0] for call in cursor.execute.call_args_list)


def test_reset_covers_only_declared_objects_without_cascade():
    schema = paths.DATABASE_SCHEMA.read_text(encoding="utf-8")
    objects = re.findall(r"CREATE (?:OR REPLACE )?(?:MATERIALIZED VIEW|TABLE|VIEW) (\w+)", schema)
    cursor = MagicMock()
    cursor.fetchone.return_value = (load.DATABASE_OWNER,)
    cursor.fetchall.return_value = [(name, "TABLE", load.DATABASE_OWNER) for name in objects]
    load.reset_schema(cursor)
    sql = cursor.execute.call_args.args[0]
    assert "CASCADE" not in sql
    assert set(re.findall(r"public\.(\w+)", sql)) == set(objects)


def test_office_coordinates_never_fill_a_receipt(monkeypatch):
    place = ["1 MAIN ST", None, "BOSTON", "MA", "02110"]
    records = [[*place, None, None], [*place, 42.1, -71.1]]
    df = pd.DataFrame(records, columns=[*common.ADDRESS_COLUMNS, *common.POINT_COLUMNS])
    offices = pd.DataFrame([["FIRM", *place, 42.2, -71.2]], columns=common.OFFICE_COLUMNS)
    monkeypatch.setattr(tables, "insert_rows", MagicMock())
    locations = tables.load_addresses(None, df, offices).set_index("address_id")
    assert len(locations) == 3
    assert pd.isna(locations.at[df.at[0, "address_id"], "latitude"])
    assert locations.at[df.at[1, "address_id"], "latitude"] == 42.1


@pytest.mark.parametrize("matches", [True, False])
def test_reset_only_removes_the_previous_pipeline_view(matches):
    cursor = MagicMock()
    cursor.fetchone.side_effect = [(load.DATABASE_OWNER,), (matches,)]
    cursor.fetchall.return_value = [("donations", "VIEW", load.DATABASE_OWNER)]
    if matches:
        load.reset_schema(cursor)
        assert any(
            "DROP VIEW pg_temp.expected_legacy, public.donations" in call.args[0]
            for call in cursor.execute.call_args_list
        )
    else:
        with pytest.raises(RuntimeError, match="Unexpected public view"):
            load.reset_schema(cursor)
        assert all("DROP " not in call.args[0] for call in cursor.execute.call_args_list)


def test_joint_hold_membership_checks_each_receipt():

    groups = pd.Series({"1": "JOINT|1", "2": "JOINT|2", "3": ""})
    data = pd.DataFrame(
        {
            "sub_id": ["2", "1", "3"],
            "identity_status": ["held", "held", "confirmed"],
            "entity_type": ["INDIVIDUAL"] * 3,
            "donor_key": [keys.build_hold_key("JOINT|2"), keys.build_hold_key("JOINT|1"), "person"],
        }
    )
    assert load.check_hold_membership(data, groups).tolist() == [True, True, False]
    for col, value in [
        ("donor_key", data.at[1, "donor_key"]),
        ("identity_status", "confirmed"),
        ("entity_type", "ORGANIZATION"),
    ]:
        broken = data.copy()
        broken.at[0, col] = value
        with pytest.raises(ValueError):
            load.check_hold_membership(broken, groups)


@pytest.mark.skipif(sqlite3.sqlite_version_info < (3, 39, 0), reason="FULL JOIN needs SQLite 3.39")
@pytest.mark.parametrize(
    "change",
    [
        "DELETE FROM mv_donor_profile WHERE donor_key = 'a'",
        "DELETE FROM giving WHERE donor_key = 'a'",
        "INSERT INTO mv_donor_profile SELECT * FROM mv_donor_profile WHERE donor_key = 'a'",
        "UPDATE mv_donor_profile SET total_amount = 100 - total_amount",
        "UPDATE mv_donor_profile SET total_amount = NULL",
        "UPDATE mv_donor_profile SET donation_count = 1",
        "UPDATE mv_donor_profile SET identity_status = 'confirmed'",
        "UPDATE mv_donor_profile SET entity_type = 'ORGANIZATION'",
        "UPDATE mv_donor_profile SET joint_unallocated = FALSE",
        "UPDATE mv_donor_profile SET last_name = 'DOE' WHERE donor_key = 'b'",
        "INSERT INTO giving SELECT * FROM giving WHERE donor_key = 'b'; "
        "UPDATE mv_donor_profile SET donation_count = 2, total_amount = 40 WHERE donor_key = 'b'",
    ],
)
def test_profile_reconciliation_rejects_drift(change):
    with closing(sqlite3.connect(":memory:")) as db:
        cursor = db.cursor()
        cursor.executescript("""
            CREATE TABLE giving (donor_key, identity_status, entity_type, joint_unallocated, amount);
            CREATE TABLE mv_donor_profile (donor_key, identity_status, entity_type, joint_unallocated,
                                           donation_count, total_amount, first_name, last_name);
            INSERT INTO giving VALUES
                ('a', 'confirmed', 'INDIVIDUAL', FALSE, 100),
                ('a', 'confirmed', 'INDIVIDUAL', FALSE, -20),
                ('b', 'held', 'INDIVIDUAL', TRUE, 20);
            INSERT INTO mv_donor_profile VALUES
                ('a', 'confirmed', 'INDIVIDUAL', FALSE, 2, 80, 'Alex', 'Doe'),
                ('b', 'held', 'INDIVIDUAL', TRUE, 1, 20, NULL, NULL);
        """)
        load.check_donor_profiles(cursor)
        cursor.executescript(change)
        with pytest.raises(RuntimeError, match="Donor profile differs"):
            load.check_donor_profiles(cursor)
