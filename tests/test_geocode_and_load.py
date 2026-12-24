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
    point = services._read_nominatim_answer([house], "12 MAIN ST|NEW YORK|NY|10001")
    assert (point["lat"], point["lng"]) == (40.7, -74.0)
    assert services._read_nominatim_answer([house], "13 MAIN ST|NEW YORK|NY|10001") is None
    area = {**house, "address": address | {"house_number": ""}}
    assert services._read_nominatim_answer([area], "MAIN ST|NEW YORK|NY|10001") is None


def test_a_house_number_reads_the_same_with_and_without_its_hyphen():
    answer = ["0", "", "Match", "Exact", "86-90 PALERMO ST, HOLLIS, NY, 11423", "-73.77,40.72"]
    assert services._read_census_batch_row(answer, "8690 PALERMO ST|HOLLIS|NY|11423")["lat"] == 40.72
    assert "lat" not in services._read_census_batch_row(answer, "8692 PALERMO ST|HOLLIS|NY|11423")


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


def test_the_load_stops_when_the_totals_differ():
    df = pd.DataFrame(
        {
            "committee_id": pd.array([1, 1, 2], dtype="Int64"),
            "election_cycle": [2024, 2024, 2026],
            "amount": [10.5, 4.5, 100.0],
        }
    )
    cursor = Mock(spec_set=["execute", "fetchall"])
    totals = [(1, 2024, 2, Decimal("15.00")), (2, 2026, 1, Decimal("100.00"))]
    cursor.fetchall.return_value = totals
    loader.check_loaded_totals(cursor, df)
    cursor.fetchall.return_value = totals[:1]
    with pytest.raises(RuntimeError, match="differ from the cleaned file"):
        loader.check_loaded_totals(cursor, df)
