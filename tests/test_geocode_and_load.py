"""Hard rules of the map points and the loader."""

from decimal import Decimal
from unittest.mock import Mock

import pandas as pd
import pytest

from fec import geocode, loader
from fec.database import tables
from fec.geocoding import services
from fec.shared import filing_columns

ADDRESS_COLUMNS = filing_columns.ADDRESS_COLUMNS


def test_residential_building_is_a_house_but_a_residential_area_is_not():
    address = {"house_number": "12", "state_code": "US-NY", "postcode": "10001"}
    result = {"type": "residential", "address": address, "lat": "40.7", "lon": "-74.0"}
    key = "12 MAIN ST|NEW YORK|NY|10001"
    assert services._read_nominatim_answer([result], key) is None
    building = {**result, "category": "building"}
    point = services._read_nominatim_answer([building], key)
    assert (point["lat"], point["lng"]) == (40.7, -74.0)
    assert services._read_nominatim_answer([building], "13 MAIN ST|NEW YORK|NY|10001") is None


def test_a_house_number_reads_the_same_with_and_without_its_hyphen():
    answer = ["0", "", "Match", "Exact", "86-90 PALERMO ST, HOLLIS, NY, 11423", "-73.77,40.72"]
    assert services._read_census_batch_row(answer, "8690 PALERMO ST|HOLLIS|NY|11423")["lat"] == 40.72
    assert "lat" not in services._read_census_batch_row(answer, "8692 PALERMO ST|HOLLIS|NY|11423")


# Return one office row.
def _office(name, street, latitude, longitude):
    place = {"street_1": street, "street_2": "", "city": "NEW YORK", "state_code": "NY", "zip_code": "10017"}
    return {"employer_name": name, **place, "latitude": latitude, "longitude": longitude}


def test_an_office_takes_the_maps_point_and_never_loses_its_reference_point():
    offices = pd.DataFrame(
        [
            _office("ACME", "1 PARK AVE", "40.1", "-73.1"),
            _office("ACME BANK", "1 PARK AVE", "40.2", "-73.2"),
            _office("BOLT", "2 PARK AVE", "40.3", "-73.3"),
            _office("BOLT BANK", "2 PARK AVE", "", ""),
            _office("CORD", "3 PARK AVE", "", ""),
            _office("DUNE", "4 PARK AVE", "", ""),
        ]
    )
    filings = pd.DataFrame({"latitude": [], "longitude": [], **{column: [] for column in ADDRESS_COLUMNS}})
    asked = set(geocode.find_unplaced_offices(offices))
    assert asked == {f"{number} PARK AVE|NEW YORK|NY|10017" for number in (1, 3, 4)}
    cache = {"3 PARK AVE|NEW YORK|NY|10017": {"lat": 40.5, "lng": -73.5, "source": "census", "country": "US"}}
    geocode.set_office_points(offices, filings, cache)
    assert offices["latitude"].tolist() == ["40.1", "40.1", "40.3", "40.3", "40.5", ""]


def test_insert_preserves_source_values_and_sends_sql_nulls(monkeypatch):
    sent = []
    monkeypatch.setattr(tables, "execute_values", lambda cursor, sql, rows, page_size: sent.extend(rows))
    frame = pd.DataFrame({"first_name": ["JANE", pd.NA], "last_name": ["SMITH", "JONES"]})
    tables.insert_rows(None, "donors", frame)
    assert sent == [("Jane", "Smith"), (None, "Jones")]
    assert frame.at[0, "first_name"] == "JANE"


def test_the_load_stops_when_the_totals_differ():
    df = pd.DataFrame(
        {
            "committee_id": pd.array([1, 1, 2], dtype="Int64"),
            "two_year_transaction_period": [2024, 2024, 2026],
            "contribution_receipt_amount": [10.5, 4.5, 100.0],
        }
    )
    cursor = Mock(spec_set=["execute", "fetchall"])
    totals = [(1, 2024, 2, Decimal("15.00")), (2, 2026, 1, Decimal("100.00"))]
    cursor.fetchall.return_value = totals
    loader.check_loaded_totals(cursor, df)
    cursor.fetchall.return_value = totals[:1]
    with pytest.raises(RuntimeError, match="differ from the cleaned file"):
        loader.check_loaded_totals(cursor, df)
