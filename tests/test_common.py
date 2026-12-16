"""Tests of the shared column checks between stages."""

import pytest

from fec.common.columns import CLEAN_COLUMNS, LOADED_COLUMNS, ContractError, check_input


def test_each_stage_accepts_the_file_the_stage_before_it_writes():
    check_input("geocode.py", CLEAN_COLUMNS)
    check_input("loader.py", LOADED_COLUMNS, LOADED_COLUMNS)
    assert set(LOADED_COLUMNS) == {*CLEAN_COLUMNS, "latitude", "longitude"}


def test_a_stage_refuses_a_file_missing_a_column():
    with pytest.raises(ContractError, match="needs columns sub_id"):
        check_input("geocode.py", CLEAN_COLUMNS[1:])
    with pytest.raises(ContractError, match=r"loader\.py needs columns latitude, longitude, employer_status"):
        check_input("loader.py", CLEAN_COLUMNS[:-1], LOADED_COLUMNS)
