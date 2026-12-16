"""Tests of the shared column checks between stages."""

import pytest

from fec import common


def test_each_stage_accepts_the_file_the_stage_before_it_writes():
    common.check_input("geocode.py", common.CLEANED_COLUMNS)
    common.check_input("loader.py", common.LOADED_COLUMNS, common.LOADED_COLUMNS)
    assert sorted(common.LOADED_COLUMNS) == sorted([*common.CLEANED_COLUMNS, "latitude", "longitude"])


def test_a_stage_refuses_a_file_missing_a_column(caplog):
    with pytest.raises(SystemExit):
        common.check_input("geocode.py", common.CLEANED_COLUMNS[1:])
    assert "geocode.py needs columns sub_id" in caplog.text
    with pytest.raises(SystemExit):
        common.check_input("loader.py", common.CLEANED_COLUMNS[:-1], common.LOADED_COLUMNS)
    assert "loader.py needs columns latitude, longitude, employer_status" in caplog.text
