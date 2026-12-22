"""Hard rules of the map points and the loader."""

from decimal import Decimal
from unittest.mock import Mock

import pandas as pd
import pytest

from fec import loader
from fec.database import tables
from fec.geocoding import services


def test_residential_building_is_a_house_but_a_residential_area_is_not():
    address = {"house_number": "12", "state_code": "US-NY", "postcode": "10001"}
    result = {"type": "residential", "address": address, "lat": "40.7", "lon": "-74.0"}
    key = "12 MAIN ST|NEW YORK|NY|10001"
    assert services._read_nominatim_answer([result], key) is None
    building = {**result, "category": "building"}
    point = services._read_nominatim_answer([building], key)
    assert (point["lat"], point["lng"]) == (40.7, -74.0)
    assert services._read_nominatim_answer([building], "13 MAIN ST|NEW YORK|NY|10001") is None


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
