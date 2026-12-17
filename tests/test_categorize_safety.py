"""Check offline occupation proposals and reviewed labels."""

import json
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from fec import categorize, common, paths
from fec.clean import work


def _response(rows, reason="end_turn"):
    """Build an offline model response."""
    content = [SimpleNamespace(type="text", text=json.dumps({"answers": rows}))]
    return SimpleNamespace(stop_reason=reason, content=content)


@pytest.fixture
def offline(tmp_path, monkeypatch):
    """Run the command with temporary files and simulated responses."""
    table = tmp_path / "occupations.csv"
    table.write_text("text,occupation,status,category,source\nTEST,,,OTHER,manual\n")
    report = tmp_path / "new_occupations.csv"
    report.write_text("contributor_occupation,read_otherwise\nACMIO,False\nREMD,False\nEXCLUDED,True\nTEST,False\n")
    monkeypatch.setattr(paths, "OCCUPATIONS", table)
    monkeypatch.setattr(paths, "REPORTS_DIR", tmp_path)
    monkeypatch.setattr(paths, "NEW_OCCUPATIONS_REPORT", report)
    monkeypatch.setattr(paths, "RAW_FILINGS", tmp_path / "raw.csv")
    monkeypatch.setattr(sys, "argv", ["categorize.py"])
    monkeypatch.setattr(common, "load_env", Mock())
    monkeypatch.setattr(common, "get_env", Mock(return_value="dummy"))
    client = Mock()
    monkeypatch.setattr(categorize.anthropic, "Anthropic", Mock(return_value=client))
    return client.messages.create


def test_proposals_are_not_active_rules(offline, tmp_path, monkeypatch, caplog):
    original = paths.OCCUPATIONS.read_bytes()
    offline.return_value = _response([{"id": 1, "category": "UNSURE"}, {"id": 0, "category": "OTHER"}])
    categorize.main()
    assert paths.OCCUPATIONS.read_bytes() == original
    assert "EXCLUDED" not in offline.call_args.kwargs["messages"][0]["content"]
    report = tmp_path / "occupation_proposals.csv"
    rows = common.read_rows(report)
    assert [(row["text"], row["category"]) for row in rows] == [("ACMIO", "OTHER"), ("REMD", "UNSURE")]
    with paths.OCCUPATIONS.open("a") as table:
        table.write("ACMIO,,,OTHER,manual\nREMD,,,OTHER,manual\n")
    monkeypatch.setattr(sys, "argv", ["categorize.py", "--evaluate", str(report)])
    with caplog.at_level("INFO"):
        categorize.main()
    assert "Total 2, reviewed 2, answered among reviewed 1, correct 1" in caplog.text
    offline.assert_called_once()


@pytest.mark.parametrize(
    "response",
    [
        _response([], "refusal"),
        _response([], "max_tokens"),
        _response([]),
        _response([{"id": 0, "category": "OTHER"}, {"id": 0, "category": "UNSURE"}]),
        _response([{"id": 1, "category": "OTHER"}]),
        _response([{"id": False, "category": "OTHER"}]),
        _response([{"id": 0, "category": "RETIRED"}]),
    ],
)
def test_invalid_second_batch_preserves_previous_report(offline, tmp_path, monkeypatch, response):
    monkeypatch.setattr(categorize, "TEXTS_PER_REQUEST", 1)
    offline.side_effect = [_response([{"id": 0, "category": "OTHER"}]), response]
    report = tmp_path / "occupation_proposals.csv"
    report.write_text("previous")
    with pytest.raises(SystemExit):
        categorize.main()
    assert report.read_text() == "previous"


def test_pending_publication_blocks_proposals(offline, tmp_path):
    (tmp_path / ".pull-pending.tmp").mkdir()
    with pytest.raises(SystemExit):
        categorize.main()
    offline.assert_not_called()


@pytest.mark.parametrize(
    ("source", "category"), [("categorize.py pending", ""), ("reviewed: categorize.py approved", "OTHER")]
)
def test_suggestions_never_erase_future_employer(source, category):
    row = {"text": "ACMIO", "occupation": "", "status": "", "category": "OTHER", "source": source}
    rules = work.WorkRules(work.build_company_names([]), work.build_occupations([row]))
    filer = ("JOHN", "SMITH")
    assert work.read_filing_work("ACMIO", "", filer, rules) == ("ACMIO", "", "NO OCCUPATION", "")
    assert work.read_filing_work("", "ACMIO", filer, rules) == ("", "ACMIO", category, "")


def test_reviewed_label_cannot_change_status():
    with pytest.raises(ValueError, match="only label"):
        work.build_occupations(
            [
                {
                    "text": "ACMIO",
                    "occupation": "",
                    "status": "",
                    "category": "RETIRED",
                    "source": "reviewed: categorize.py",
                }
            ]
        )
