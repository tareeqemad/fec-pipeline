"""Tests of the shared column checks between stages."""

import pytest

from fec.common.columns import CLEAN_COLUMNS, LOADED_COLUMNS, ContractError, check_input, check_loadable, check_output


def test_each_stage_accepts_the_file_the_stage_before_it_writes():
    cleaned = [*CLEAN_COLUMNS, "employer_status"]
    check_input("geocode.py", cleaned)
    check_loadable([*CLEAN_COLUMNS, "latitude", "longitude", "employer_status"])
    assert set(LOADED_COLUMNS) == {*cleaned, "latitude", "longitude"}


def test_a_stage_refuses_a_file_missing_a_column():
    with pytest.raises(ContractError, match="needs columns sub_id"):
        check_input("geocode.py", CLEAN_COLUMNS[1:])
    with pytest.raises(ContractError, match="not the finished file: missing employer_status"):
        check_loadable([*CLEAN_COLUMNS, "latitude", "longitude"])


def test_a_stage_refuses_to_write_missing_extra_or_repeated_columns():
    with pytest.raises(ContractError, match="missing b; unexpected _work; duplicated a"):
        check_output("clean.py", ["a", "a", "_work"], ["a", "b"])


def test_a_key_written_twice_in_a_map_stops_the_run(tmp_path):
    from fec.vocabulary.tables import read_map

    table = tmp_path / "nicknames.csv"
    table.write_text("nickname,name\nBOB,ROBERT\nBOB,ROBERTA\n")
    with pytest.raises(ValueError, match="'BOB' twice"):
        read_map(table)
