"""Tests of the pull stage: rate limits, retries, paging and appending only new filings."""

import csv

import pytest
import requests

import fec.pull as pull


class Response:
    def __init__(self, status_code=200, data=None, headers=None, text=""):
        self.status_code = status_code
        self.data = data if data is not None else {"results": []}
        self.headers = headers or {}
        self.text = text

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"{self.status_code} Error for url: https://fec/?api_key=secret")

    def json(self):
        return self.data


class Session:
    """Answer each request with the next prepared response, remembering the parameters sent."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.params_sent = []
        self.headers = {}

    def get(self, url, params, timeout):
        assert url == pull.BASE_URL and timeout == (10, 180)
        self.params_sent.append(dict(params))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


@pytest.fixture
def delays(monkeypatch):
    """Replace sleeping by a list of the delays asked for."""
    asked = []
    monkeypatch.setattr(pull, "sleep", asked.append)
    return asked


def test_one_retry_rule_waits_as_the_server_asks_else_doubling(delays):
    over_limit = Response(200, text='{"error": {"code": "OVER_RATE_LIMIT"}}')
    session = Session(
        Response(429, headers={"Retry-After": "30"}),
        over_limit,
        requests.exceptions.ConnectionError("down"),
        Response(503, headers={"Retry-After": "7"}),
        Response(502, headers={"Retry-After": "soon"}),
        Response(200, {"results": [1]}),
    )

    assert pull.fetch_page(session, {"api_key": "secret"}, 0) == {"results": [1]}
    # Retry-After when readable, else 1s, 2s, 4s ... by the number of the attempt.
    assert delays == [30, 2, 4, 7, 16]


def test_fetch_page_gives_up_when_the_waits_pass_the_limit(monkeypatch, delays):
    monkeypatch.setattr(pull, "MAX_TOTAL_WAIT", 10)
    with pytest.raises(pull.PullError, match="HTTP 500: the FEC did not answer"):
        pull.fetch_page(Session(*[Response(500) for _ in range(6)]), {"api_key": "secret"}, 0)
    assert delays == [1, 2, 4]  # the next wait, 8 seconds, would pass 10

    unreachable = [requests.exceptions.ReadTimeout("slow") for _ in range(6)]
    with pytest.raises(pull.PullError, match="ReadTimeout: the FEC did not answer"):
        pull.fetch_page(Session(*unreachable), {"api_key": "secret"}, 0)


def test_a_retry_after_of_zero_waits_one_second_and_still_ends(delays):
    # A Retry-After of 0 (or less) waits 1 second, so the waits reach MAX_TOTAL_WAIT and the pull stops.
    for status in (503, 429):
        delays.clear()
        answers = [Response(status, headers={"Retry-After": "0"}) for _ in range(pull.MAX_TOTAL_WAIT + 1)]
        with pytest.raises(pull.PullError, match=f"HTTP {status}: the FEC did not answer after 65 minutes"):
            pull.fetch_page(Session(*answers), {"api_key": "secret"}, 0)
        assert set(delays) == {1.0} and len(delays) == pull.MAX_TOTAL_WAIT
    with pytest.raises(pull.PullError):
        pull.fetch_page(Session(*[Response(503, headers={"Retry-After": "-5"})] * 4000), {"api_key": "k"}, 0)


def test_fetch_page_reports_a_refused_request_without_the_key():
    for status, message in ((403, "key is invalid or expired"), (404, "was not found")):
        with pytest.raises(pull.PullError, match=message):
            pull.fetch_page(Session(Response(status)), {"api_key": "secret"}, 0)
    with pytest.raises(pull.PullError) as raised:
        pull.fetch_page(Session(Response(400)), {"api_key": "secret"}, 0)
    assert "api_key=***" in str(raised.value) and "secret" not in str(raised.value)


def test_iter_pages_follows_the_cursor_until_a_page_has_no_results_or_no_cursor():
    cursor = {"last_index": "230", "last_contribution_receipt_date": "2026-03-01"}
    first = {"results": [{"sub_id": "1"}], "pagination": {"last_indexes": cursor}}
    empty = {"results": [], "pagination": {"last_indexes": cursor}}
    session = Session(Response(200, first), Response(200, empty))
    params = {"api_key": "secret", "per_page": 100}

    assert list(pull.iter_pages(session, params, 0)) == [first, empty]
    assert session.params_sent == [params, {**params, **cursor}]

    last = {"results": [{"sub_id": "2"}], "pagination": {"last_indexes": None}}
    assert list(pull.iter_pages(Session(Response(200, last)), params, 0)) == [last]


def test_request_starts_are_spaced_also_before_a_retry(monkeypatch):
    clock = iter([1000.0, 1000.0, 1001.0, 1004.0])
    asked = []
    monkeypatch.setattr(pull, "monotonic", lambda: next(clock))
    monkeypatch.setattr(pull, "sleep", asked.append)
    monkeypatch.setattr(pull, "_last_request", float("-inf"))
    session = Session(requests.exceptions.ConnectionError("down"), Response(200, {"results": [1]}))

    assert pull.fetch_page(session, {"api_key": "secret"}, 4.0) == {"results": [1]}
    # The retry delay; then, 1 second after the first request started, the rest of the 4 seconds between starts.
    assert asked == [1, 3.0]


def test_raw_row_keeps_the_date_and_refuses_an_unreadable_amount():
    result = {"contribution_receipt_date": "2026-08-31T00:00:00", "contribution_receipt_amount": "10", "sub_id": 7}
    row = pull.raw_row("7", result)
    assert row["sub_id"] == "7" and row["contribution_receipt_date"] == "2026-08-31"
    assert str(row["contribution_receipt_amount"]) == "10"
    assert pull.raw_row("7", {"contribution_receipt_amount": 5})["contribution_receipt_date"] is None

    for amount in (None, "", "ten", "NaN", "Infinity"):
        with pytest.raises(ValueError, match="Invalid contribution_receipt_amount for sub_id 7"):
            pull.raw_row("7", {"contribution_receipt_amount": amount})


def _filing(sub_id, **fields):
    return {
        "sub_id": sub_id,
        "committee_id": "C00000001",
        "two_year_transaction_period": 2026,
        "contribution_receipt_date": "2026-08-31T00:00:00",
        "contribution_receipt_amount": 10,
        **fields,
    }


def test_pull_committee_appends_only_new_sub_ids(tmp_path, monkeypatch, caplog):
    csv_path = tmp_path / "contributions.csv"
    _write_raw(csv_path, [_filing("1")])

    late_filing = _filing(
        "2",
        contributor_name="JOSÉ TEST",
        contribution_receipt_date="2026-02-03T12:00:00",
        contribution_receipt_amount="25.50",
        entity_type="ind",
    )
    cursor = {"last_index": "2", "last_contribution_receipt_date": "2026-02-03"}
    pages = [
        {
            "results": [_filing("1"), late_filing, late_filing, {"committee_id": "C00000001"}],
            "pagination": {"count": 150, "last_indexes": cursor},
        },
        {"results": [late_filing], "pagination": {"count": 150}},
    ]
    sessions = []

    def fake_session():
        sessions.append(Session(*[Response(200, page) for page in pages]))
        return sessions[-1]

    monkeypatch.setattr(pull, "RAW_CSV", csv_path)
    monkeypatch.setattr(pull.requests, "Session", fake_session)
    monkeypatch.setenv("FEC_API_KEY", "test")
    monkeypatch.setenv("FEC_RPM", "600000")

    caplog.set_level("INFO")
    pull.pull_committee("C00000001", 2026)
    assert "new=1 skipped=3 no_sub_id=1 pages=2" in caplog.records[-1].getMessage()
    pull.pull_committee("C00000001", 2026)

    with csv_path.open(encoding="utf-8-sig", newline="") as handle:
        saved = list(csv.DictReader(handle))
    assert [row["sub_id"] for row in saved] == ["1", "2"]
    assert saved[1]["contributor_name"] == "JOSÉ TEST"
    assert saved[1]["contribution_receipt_date"] == "2026-02-03"
    assert saved[0]["contribution_receipt_amount"] == "10"
    assert saved[1]["contribution_receipt_amount"] == "25.50"
    # The FEC's own fields are columns of the same row, written as the API gives them, uppercased.
    assert [saved[1][column] for column in pull.SOURCE_FIELDS] == ["IND", "", ""]

    first_request, second_request = sessions[0].params_sent
    assert first_request == {
        "api_key": "test",
        "committee_id": "C00000001",
        "two_year_transaction_period": 2026,
        "sort": "-contribution_receipt_date",
        "per_page": 100,
        "fields": ",".join(pull.FIELDS),
    }
    assert second_request == {**first_request, **cursor}
    assert sessions[0].headers == {"User-Agent": "fec-pull/1.0", "Accept-Encoding": "gzip, deflate"}


def test_raw_row_keeps_the_fec_source_fields():
    row = pull.raw_row("5", {"entity_type": "org ", "contributor_id": "C00000935", "contribution_receipt_amount": 1})
    assert (row["fec_entity_type"], row["fec_contributor_id"], row["fec_image_number"]) == ("ORG", "C00000935", "")


def test_pull_stops_before_appending_to_a_raw_file_of_other_columns(tmp_path, monkeypatch):
    (tmp_path / "contributions.csv").write_text("sub_id,contributor_year\n1,2026\n", "utf-8")
    with pytest.raises(pull.PullError, match="other columns"):
        _pull_with_pages(tmp_path, monkeypatch, [])


def test_main_checks_the_committee_and_rounds_the_period(monkeypatch):
    pulled = []
    monkeypatch.setattr(pull, "committee_id_to_name", lambda: {"C00000001": "TEST"})
    monkeypatch.setattr(pull, "pull_committee", lambda committee_id, period: pulled.append((committee_id, period)))

    assert pull.main(["c00000001", "--period", "2025"]) == 0
    assert pull.main(["C00000001", "--period", "2026"]) == 0
    assert pulled == [("C00000001", 2026), ("C00000001", 2026)]
    with pytest.raises(SystemExit):
        pull.main(["C00000002"])


def test_main_returns_2_when_the_pull_cannot_continue(monkeypatch):
    monkeypatch.setattr(pull, "committee_id_to_name", lambda: {"C00000001": "TEST"})
    monkeypatch.delenv("FEC_API_KEY", raising=False)
    monkeypatch.setattr(pull, "load_env", lambda: None)
    assert pull.main(["C00000001"]) == 2


def test_fetch_page_reports_an_answer_that_is_not_json():
    class NotJson(Response):
        def json(self):
            raise requests.exceptions.JSONDecodeError("no JSON", "", 0)

    with pytest.raises(pull.PullError, match="invalid JSON"):
        pull.fetch_page(Session(NotJson()), {"api_key": "secret"}, 0)


def test_main_returns_1_when_the_pull_fails_for_another_reason(monkeypatch, caplog):
    def fail(committee_id, period):
        raise OSError("disk full")

    monkeypatch.setattr(pull, "committee_id_to_name", lambda: {"C00000001": "TEST"})
    monkeypatch.setattr(pull, "load_env", lambda: None)
    monkeypatch.setattr(pull, "pull_committee", fail)
    assert pull.main(["C00000001"]) == 1
    # The traceback is logged with the message, so the failing line can be found.
    assert caplog.records[-1].exc_info is not None


def test_saved_ids_are_read_from_a_file_excel_saved_and_from_an_empty_one(tmp_path):
    saved = tmp_path / "contributions.csv"
    _write_raw(saved, [_filing("7"), _filing("8", committee_id="C00000002")], encoding="utf-8-sig")
    assert pull.saved_ids(saved, "C00000001", 2026) == {"7"}
    saved.write_text("", "utf-8")
    assert pull.saved_ids(saved, "C00000001", 2026) == set()
    assert pull.saved_ids(tmp_path / "missing.csv", "C00000001", 2026) == set()


def _write_raw(path, filings, encoding="utf-8"):
    """Write a raw file of these filings, as pull.py writes it."""
    with path.open("w", newline="", encoding=encoding) as handle:
        writer = csv.DictWriter(handle, fieldnames=pull.COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(pull.raw_row(filing["sub_id"], filing) for filing in filings)


def _pull_with_pages(tmp_path, monkeypatch, pages):
    """Point the pull at files in tmp_path and answer its requests with these pages."""
    monkeypatch.setattr(pull, "RAW_CSV", tmp_path / "contributions.csv")
    monkeypatch.setattr(pull, "REPLACED_FILINGS_CSV", tmp_path / "replaced_filings.csv")
    monkeypatch.setattr(pull, "RULES_DIR", tmp_path / "rules")
    monkeypatch.setattr(pull, "DONOR_KEYS_CSV", tmp_path / "donor_keys.csv")
    monkeypatch.setattr(pull.requests, "Session", lambda: Session(*[Response(200, page) for page in pages]))
    monkeypatch.setenv("FEC_API_KEY", "test")
    monkeypatch.setenv("FEC_RPM", "600000")
    pull.pull_committee("C00000001", 2026)


def test_an_amended_filing_replaces_the_saved_one_and_rules_follow_it(tmp_path, monkeypatch):
    _write_raw(tmp_path / "contributions.csv", [_filing(sub_id, transaction_id=f"T{sub_id}") for sub_id in "123"])
    (tmp_path / "rules").mkdir()
    (tmp_path / "rules" / "filing_corrections.csv").write_text("sub_id,note\n2,kept as reviewed\n", encoding="utf-8")
    (tmp_path / "donor_keys.csv").write_text("sub_id,donor_key\n2,abc\n", encoding="utf-8")

    # The FEC now lists 1 as before, 9 in place of 2 (same transaction), and no longer lists 3.
    amended = _filing("9", transaction_id="T2", contributor_name="FIXED, NAME")
    page = {"results": [_filing("1", transaction_id="T1"), amended], "pagination": {"count": 2}}
    _pull_with_pages(tmp_path, monkeypatch, [page])

    with (tmp_path / "contributions.csv").open(encoding="utf-8", newline="") as handle:
        saved = list(csv.DictReader(handle))
    assert [(row["sub_id"], row["contributor_name"]) for row in saved] == [("1", ""), ("9", "FIXED, NAME")]
    with (tmp_path / "replaced_filings.csv").open(encoding="utf-8", newline="") as handle:
        assert [(row["old_sub_id"], row["new_sub_id"]) for row in csv.DictReader(handle)] == [("2", "9"), ("3", "")]
    assert (tmp_path / "rules" / "filing_corrections.csv").read_text(
        encoding="utf-8"
    ) == "sub_id,note\n9,kept as reviewed\n"
    assert (tmp_path / "donor_keys.csv").read_text(encoding="utf-8") == "sub_id,donor_key\n9,abc\n"


def test_replaced_filings_leave_an_lf_file_with_a_multiline_cell_whole(tmp_path, monkeypatch):
    raw = tmp_path / "contributions.csv"
    two_lines = _filing("1", transaction_id="T1", contributor_name="TWO\nLINES")
    _write_raw(raw, [two_lines, _filing("2", transaction_id="T2"), _filing("3", transaction_id="T3")])
    (tmp_path / "rules").mkdir()
    # Only a column that names a filing follows the new ID; the source keeps the sub_id that was read.
    (tmp_path / "rules" / "address_rules.csv").write_text("match_sub_id,source\n2,read filing 2\n", encoding="utf-8")

    amended = _filing("9", transaction_id="T2")
    page = {"results": [_filing("1", transaction_id="T1"), amended, _filing("3", transaction_id="T3")]}
    page["pagination"] = {"count": 3}
    _pull_with_pages(tmp_path, monkeypatch, [page])
    _pull_with_pages(tmp_path, monkeypatch, [page])

    assert b"\r" not in raw.read_bytes()
    with raw.open(encoding="utf-8", newline="") as handle:
        saved = list(csv.DictReader(handle))
    assert [row["sub_id"] for row in saved] == ["1", "3", "9"]
    assert saved[0]["contributor_name"] == "TWO\nLINES"
    rules = (tmp_path / "rules" / "address_rules.csv").read_text(encoding="utf-8")
    assert rules == "match_sub_id,source\n9,read filing 2\n"
    assert not list(tmp_path.glob("*.tmp"))


def test_a_cut_scan_removes_no_saved_filing(tmp_path, monkeypatch):
    _write_raw(tmp_path / "contributions.csv", [_filing("1", transaction_id="T1"), _filing("2", transaction_id="T2")])

    # The FEC says 2 filings exist, but the scan only saw one of them.
    _pull_with_pages(
        tmp_path, monkeypatch, [{"results": [_filing("1", transaction_id="T1")], "pagination": {"count": 2}}]
    )

    with (tmp_path / "contributions.csv").open(encoding="utf-8", newline="") as handle:
        assert [row["sub_id"] for row in csv.DictReader(handle)] == ["1", "2"]
    assert not (tmp_path / "replaced_filings.csv").exists()


def test_a_run_with_no_new_filing_leaves_the_raw_file_bytes_as_they_were(tmp_path, monkeypatch):
    raw = tmp_path / "contributions.csv"
    _write_raw(
        raw, [_filing("1", transaction_id="T1", contributor_name='SAID "HI"'), _filing("2", transaction_id="T2")]
    )
    before = raw.read_bytes()
    page = {
        "results": [_filing("1", transaction_id="T1"), _filing("2", transaction_id="T2")],
        "pagination": {"count": 2},
    }
    _pull_with_pages(tmp_path, monkeypatch, [page])
    assert raw.read_bytes() == before
    assert not (tmp_path / "replaced_filings.csv").exists()
