"""Catch same-name groups needing review."""

import pandas as pd
import pytest

from fec import paths, rules
from fec.clean import pipeline
from tests import test_hard_rules


def test_screen_uses_raw_name_and_requires_all_three_differences():
    rows = [
        test_hard_rules._row("1", "SMITH, SAM", "BOSTON", "MA", "02110", "1 OAK ST", "ABC"),
        test_hard_rules._row("2", "SMITH, SAM", "BOSTON", "MA", "02110", "2 OAK ST", "XYZ"),
    ]
    result = pd.DataFrame(rows).assign(donor_key="K", identity_status="confirmed")
    assert pipeline.list_namesakes(result, result).empty
    result.loc[1, "contributor_occupation"] = "ENGINEER"
    raw = result.copy()
    report = pipeline.list_namesakes(result, raw)
    assert report["sub_ids"].tolist() == ["1 2"]
    assert report["money"].tolist() == [200.0]
    raw.loc[0, "contributor_name"] = "SMITH, SAMUEL"
    assert pipeline.list_namesakes(result, raw).empty
    result.loc[0, "identity_status"] = "held"
    assert pipeline.list_namesakes(result, result).empty


def test_pending_decisions_are_valid_and_inactive():
    for path in (paths.IDENTITY_RULES, paths.ADDRESS_RULES):
        active = rules.read_rule_rows(path)
        pending = rules.read_rule_rows(paths.DATA_DIR / "pending" / path.name)
        columns = rules.RULE_FILES[path.name][1]
        active_keys = {
            (row["action"], tuple(row[field].upper() for field in columns[row["action"]].case.split()))
            for row in active
        }
        for row in pending:
            key = tuple(row[field].upper() for field in columns[row["action"]].case.split())
            assert (row["action"], key) not in active_keys


def test_interrupted_pull_blocks_reading_rules(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "RAW_FILINGS", tmp_path / "raw.csv")
    (tmp_path / ".pull-pending.tmp").mkdir()
    with pytest.raises(ValueError, match="Incomplete filing publication"):
        rules.read_rules()
