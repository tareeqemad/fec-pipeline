"""Hard rules of the map points and the loader."""

from decimal import Decimal
from unittest.mock import Mock

import pandas as pd
import pytest

from fec import geocode, loader
from fec.database import tables
from fec.geocoding import services


def test_nominatim_places_only_a_house_of_the_same_number():
    address = {"house_number": "12", "state_code": "US-NY", "postcode": "10001"}
    house = {"address": address, "lat": "40.7", "lon": "-74.0"}
    point = services.read_nominatim_answer([house], "12 MAIN ST|NEW YORK|NY|10001")
    assert (point["lat"], point["lng"]) == (40.7, -74.0)
    assert services.read_nominatim_answer([house], "13 MAIN ST|NEW YORK|NY|10001") is None
    area = {**house, "address": address | {"house_number": ""}}
    assert services.read_nominatim_answer([area], "MAIN ST|NEW YORK|NY|10001") is None


def test_a_house_number_reads_the_same_with_and_without_its_hyphen():
    answer = ["0", "", "Match", "Exact", "86-90 PALERMO ST, HOLLIS, NY, 11423", "-73.77,40.72"]
    assert services.read_census_batch_row(answer, "8690 PALERMO ST|HOLLIS|NY|11423")["lat"] == 40.72
    assert "lat" not in services.read_census_batch_row(answer, "8692 PALERMO ST|HOLLIS|NY|11423")


def test_an_address_takes_the_maps_point_and_else_the_company_files():
    keys = pd.Series([f"{number} PARK AVE|NEW YORK|NY|10017" for number in (1, 2, 2, 3, 4)])
    points = {"latitude": ["40.1", "", "40.2", "", ""], "longitude": ["-73.1", "", "-73.2", "", ""]}
    offices = pd.DataFrame(points)
    reference = geocode.read_reference_points(offices, keys)
    cache = {keys[0]: {"lat": 40.5, "lng": -73.5}, keys[3]: {"lat": 40.6, "lng": -73.6}, keys[4]: {}}
    geocode.set_points(offices, keys, geocode.choose_points(set(keys), cache, reference))
    assert offices["latitude"].fillna(0).tolist() == [40.5, 40.2, 40.2, 40.6, 0]


def test_insert_preserves_source_values_and_sends_sql_nulls(monkeypatch):
    sent = []
    monkeypatch.setattr(tables, "execute_values", lambda cursor, sql, rows, page_size: sent.extend(rows))
    frame = pd.DataFrame({"first_name": ["JANE", ""], "last_name": ["SMITH", "JONES"]})
    tables.insert_rows(None, "donors", frame)
    assert sent == [("Jane", "Smith"), (None, "Jones")]
    assert frame.at[0, "first_name"] == "JANE"


def test_the_load_stops_when_a_filing_is_not_loaded_as_cleaned():
    filing = dict.fromkeys(loader.LOADED_VALUES, "") | {"sub_id": "1", "donor_key": "abc"}
    df = pd.DataFrame([filing | {"contribution_receipt_amount": "10.5"}])
    loaded = tuple({**filing, "contribution_receipt_amount": Decimal("10.50")}[column] or None for column in df)
    of_another_donor = tuple("xyz" if value == "abc" else value for value in loaded)
    cursor = Mock(spec_set=["execute", "fetchall"])
    cursor.fetchall.return_value = [loaded]
    loader.check_loaded_filings(cursor, df)
    for rows in ([of_another_donor], [], [loaded, ("2", *loaded[1:])]):
        cursor.fetchall.return_value = rows
        with pytest.raises(RuntimeError, match="not loaded as the cleaned file has them"):
            loader.check_loaded_filings(cursor, df)


def test_holds_are_checked_against_confirmed_filings_before_loading():
    df = pd.DataFrame(
        {
            "sub_id": ["1", "2", "3"],
            "donor_key": ["known", "joint", "pac"],
            "entity_type": ["INDIVIDUAL", "INDIVIDUAL", "COMMITTEE/PAC"],
        }
    )
    cache = df.loc[[0], ["sub_id", "donor_key"]]
    loader.restore_identity_status(df, {"joint"}, cache)
    assert df["identity_status"].tolist() == ["confirmed", "held", "confirmed"]
    with pytest.raises(ValueError, match="Confirmed donor keys"):
        loader.restore_identity_status(df, set(), cache)
    with pytest.raises(ValueError, match="Confirmed donor keys"):
        loader.restore_identity_status(df, {"joint"}, cache.assign(donor_key="different"))


@pytest.mark.parametrize("column", ["previous_employer", "employer_status", "identity_status"])
def test_readback_detects_status_or_previous_employer_loss_without_a_current_job(column):
    filing = dict.fromkeys(loader.LOADED_VALUES, "") | {
        "sub_id": "1",
        "contribution_receipt_amount": "100.01",
        "entity_type": "INDIVIDUAL",
        "identity_status": "confirmed",
        "previous_employer": "ACME",
        "employer_status": "retired",
    }
    df = pd.DataFrame([filing])
    cursor = Mock(spec_set=["execute", "fetchall"])
    loaded = filing | {"contribution_receipt_amount": Decimal("100.01")}
    cursor.fetchall.return_value = [tuple(value or None for value in loaded.values())]
    loader.check_loaded_filings(cursor, df)
    loaded[column] = "held" if column == "identity_status" else None
    cursor.fetchall.return_value = [tuple(value or None for value in loaded.values())]
    with pytest.raises(RuntimeError, match="not loaded"):
        loader.check_loaded_filings(cursor, df)


@pytest.mark.parametrize("counts", [(1, 1, 2), (2, 1, 2)])
def test_giving_cannot_omit_or_duplicate_a_receipt(counts):
    cursor = Mock()
    cursor.fetchone.return_value = counts
    with pytest.raises(RuntimeError, match="giving"):
        loader.check_views(cursor)


def test_profile_mismatch_stops_the_load():
    cursor = Mock()
    cursor.fetchone.side_effect = [(2, 2, 2), (42,)]
    with pytest.raises(RuntimeError, match="confirmed receipts"):
        loader.check_views(cursor)
