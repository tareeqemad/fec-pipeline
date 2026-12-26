"""Hard rules of the pull."""

import csv
from unittest.mock import ANY, Mock

import pytest

from fec import pull
from fec.shared import files, paths


# Return one FEC API result for this sub_id.
def _filing(sub_id, **fields):
    return {
        "sub_id": sub_id,
        "transaction_id": f"T{sub_id}",
        "committee_id": "C00000001",
        "two_year_transaction_period": 2026,
        "contribution_receipt_date": "2026-08-31T00:00:00",
        "contribution_receipt_amount": 10,
        **fields,
    }


def test_pull_replaces_an_amended_filing_and_moves_the_rule_anchors(tmp_path, monkeypatch, caplog):
    with (tmp_path / "contributions.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=pull.RAW_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(pull.build_raw_row(sub_id, _filing(sub_id)) for sub_id in "123")
    (tmp_path / "rules").mkdir()
    (tmp_path / "rules" / "filing_corrections.csv").write_text("sub_id,note\n2,kept as reviewed\n", encoding="utf-8")
    merges = "action,sub_id_a,sub_id_b,review_status\nmerge_keys,1,2,verified_fec\n"
    (tmp_path / "rules" / "identity_rules.csv").write_text(merges, encoding="utf-8")
    (tmp_path / "donor_keys.csv").write_text("sub_id,donor_key\n2,abc\n", encoding="utf-8")
    page = {"results": [_filing("1"), _filing("9", transaction_id="T2", contributor_name="FIXED, NAME")]}
    page["pagination"] = {"count": 2}
    monkeypatch.setattr(paths, "RAW_FILINGS", tmp_path / "contributions.csv")
    monkeypatch.setattr(paths, "REPLACED_FILINGS", tmp_path / "replaced_filings.csv")
    monkeypatch.setattr(paths, "RULE_FILE_PATHS", tuple((tmp_path / "rules").iterdir()))
    monkeypatch.setattr(paths, "DONOR_KEYS_CACHE", tmp_path / "donor_keys.csv")
    session = Mock(spec_set=["get"])
    session.get.return_value = Mock(spec=pull.requests.Response, status_code=200, text="")
    session.get.return_value.json.return_value = page
    monkeypatch.setattr(pull, "open_session", lambda: session)
    monkeypatch.setenv("FEC_RPM", "600000")

    pull.pull_committee("C00000001", 2026, full=True)

    session.get.assert_called_once_with(pull.BASE_URL, params=ANY, timeout=pull.REQUEST_TIMEOUT)
    saved = files.read_rows(paths.RAW_FILINGS)
    assert [(row["sub_id"], row["contributor_name"]) for row in saved] == [("1", ""), ("9", "FIXED, NAME")]
    replaced = files.read_rows(paths.REPLACED_FILINGS)
    assert [(row["old_sub_id"], row["new_sub_id"]) for row in replaced] == [("2", "9"), ("3", "")]
    corrections = (tmp_path / "rules" / "filing_corrections.csv").read_text(encoding="utf-8")
    assert corrections == "sub_id,note\n9,kept as reviewed\n"
    (join,) = files.read_rows(tmp_path / "rules" / "identity_rules.csv")
    assert (join["sub_id_b"], join["review_status"]) == ("9", "proposed")
    assert (tmp_path / "donor_keys.csv").read_text(encoding="utf-8") == "sub_id,donor_key\n9,abc\n"
    assert "filing_corrections.csv: the FEC changed the text of filing 9" in caplog.text


@pytest.mark.parametrize("cut", ["2,T2,2026,C0000", "2,T2,2026,C0000\n"])
def test_pull_stops_on_a_row_an_interrupted_run_left_unfinished(tmp_path, monkeypatch, cut):
    monkeypatch.setattr(paths, "RAW_FILINGS", tmp_path / "contributions.csv")
    files.write_rows_atomic(paths.RAW_FILINGS, pull.RAW_COLUMNS, [_filing("1")])
    assert set(pull.read_saved_dates("C00000001", 2026)) == {"1"}
    with open(paths.RAW_FILINGS, "a", encoding="utf-8", newline="") as handle:
        handle.write(cut)
    with pytest.raises(pull.PullError, match="interrupted"):
        pull.read_saved_dates("C00000001", 2026)


# Return one filing of this day of August.
def _filed_on(sub_id, day):
    return _filing(sub_id, contribution_receipt_date=f"2026-08-{day}T00:00:00")


@pytest.mark.parametrize(("listed", "warned"), [(4, False), (5, True)])
def test_a_quick_pull_reads_on_from_the_last_saved_date_and_compares_the_counts(
    tmp_path, monkeypatch, caplog, listed, warned
):
    monkeypatch.setattr(paths, "RAW_FILINGS", tmp_path / "contributions.csv")
    monkeypatch.setenv("FEC_API_KEY", "test")
    saved = [pull.build_raw_row(sub_id, _filed_on(sub_id, day)) for sub_id, day in (("1", 10), ("2", 20))]
    files.write_rows_atomic(paths.RAW_FILINGS, pull.RAW_COLUMNS, saved)
    page = {"results": [_filed_on("2", 20), _filed_on("3", 20), _filed_on("4", 30)], "pagination": {"count": 3}}
    asked = Mock(return_value=iter([page]))
    monkeypatch.setattr(pull, "iter_pages", asked)
    monkeypatch.setattr(pull, "count_filings", lambda query: listed if "min_date" not in query else 0)

    pull.pull_committee("C00000001", 2026, full=False)

    query = asked.call_args.args[0]
    assert (query["min_date"], query["sort"]) == ("2026-08-20", "contribution_receipt_date")
    assert [row["sub_id"] for row in files.read_rows(paths.RAW_FILINGS)] == ["1", "2", "3", "4"]
    assert ("--full" in caplog.text) == warned


def test_the_progress_tells_new_filings_from_read_ones_and_ends_with_the_last_page(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(paths, "RAW_FILINGS", tmp_path / "contributions.csv")
    monkeypatch.setattr(pull, "PER_PAGE", 2)
    files.write_rows_atomic(paths.RAW_FILINGS, pull.RAW_COLUMNS, [pull.build_raw_row("1", _filing("1"))])
    pages = [
        {
            "results": [_filing(sub_id) for sub_id in sub_ids],
            "pagination": {"count": 3, "last_indexes": {"last_index": 1}},
        }
        for sub_ids in ("12", "3")
    ]
    fetch = Mock(side_effect=pages)
    monkeypatch.setattr(pull, "fetch_page", fetch)

    pull.pull_committee("C00000001", 2026, full=True)

    assert fetch.call_count == 2
    shown = capsys.readouterr().err.split("\r")
    assert any("2 of 3 read, 1 new" in line for line in shown)
    assert "100%" in shown[-1]
    assert "3 of 3 read, 2 new" in shown[-1]


def test_a_pull_cut_before_the_raw_file_is_rewritten_keeps_the_record_of_replaced_filings(tmp_path, monkeypatch):
    for name in ("RAW_FILINGS", "REPLACED_FILINGS", "DONOR_KEYS_CACHE"):
        monkeypatch.setattr(paths, name, tmp_path / f"{name}.csv")
    monkeypatch.setattr(paths, "RULE_FILE_PATHS", ())
    rows = [pull.build_raw_row(sub_id, _filing(sub_id, transaction_id="T1")) for sub_id in "19"]
    files.write_rows_atomic(paths.RAW_FILINGS, pull.RAW_COLUMNS, rows)
    with monkeypatch.context() as cut, pytest.raises(OSError, match="cut"):
        cut.setattr(files, "write_rows_atomic", Mock(side_effect=OSError("cut")))
        pull.drop_replaced("C00000001", 2026, {"9"})
    pull.drop_replaced("C00000001", 2026, {"9"})
    assert [row["old_sub_id"] for row in files.read_rows(paths.REPLACED_FILINGS)] == ["1"]
    assert [row["sub_id"] for row in files.read_rows(paths.RAW_FILINGS)] == ["9"]
