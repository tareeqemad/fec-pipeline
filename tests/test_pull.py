"""Tests of pull: rate limits, retries, paging, new filings."""

import csv

import pytest
import requests

from fec import common, paths, pull


class Response:
    """A fake HTTP response."""

    def __init__(self, status_code=200, data=None, headers=None, text=""):
        """Keep the status, data, headers and text."""
        self.status_code = status_code
        self.data = data if data is not None else {"results": []}
        self.headers = headers or {}
        self.text = text

    def raise_for_status(self):
        """Raise for an error status, as requests does."""
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"{self.status_code} Error for url: https://fec/?api_key=secret")

    def json(self):
        """Return the data."""
        return self.data


class Session:
    """Answer each request with the next prepared response."""

    def __init__(self, *responses):
        """Start with no responses and no requests."""
        self.responses = list(responses)
        self.params_sent = []
        self.headers = {}

    def get(self, url, params, timeout):
        """Record the parameters and return the next response."""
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
    assert delays == [30, 2, 4, 7, 16]


def test_fetch_page_gives_up_when_the_waits_pass_the_limit(monkeypatch, delays):
    monkeypatch.setattr(pull, "MAX_TOTAL_WAIT", 10)
    with pytest.raises(pull.PullError, match="HTTP 500: the FEC did not answer"):
        pull.fetch_page(Session(*[Response(500) for _ in range(6)]), {"api_key": "secret"}, 0)
    assert delays == [1, 2, 4]

    unreachable = [requests.exceptions.ReadTimeout("slow") for _ in range(6)]
    with pytest.raises(pull.PullError, match="ReadTimeout: the FEC did not answer"):
        pull.fetch_page(Session(*unreachable), {"api_key": "secret"}, 0)


def test_a_retry_after_of_zero_waits_one_second_and_still_ends(delays):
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


def test_iter_pages_follows_the_cursor_until_a_page_has_no_results_or_no_cursor(monkeypatch):
    cursor = {"last_index": "230", "last_contribution_receipt_date": "2026-03-01"}
    first = {"results": [{"sub_id": "1"}], "pagination": {"last_indexes": cursor}}
    empty = {"results": [], "pagination": {"last_indexes": cursor}}
    session = Session(Response(200, first), Response(200, empty))
    params = {"api_key": "secret", "per_page": 100}
    monkeypatch.setenv("FEC_RPM", "600000")
    monkeypatch.setattr(pull.requests, "Session", lambda: session)

    assert list(pull.iter_pages(params)) == [first, empty]
    assert session.params_sent == [params, {**params, **cursor}]

    last = {"results": [{"sub_id": "2"}], "pagination": {"last_indexes": None}}
    monkeypatch.setattr(pull.requests, "Session", lambda: Session(Response(200, last)))
    assert list(pull.iter_pages(params)) == [last]


def test_fill_source_fields_fills_only_the_three_empty_columns(tmp_path, monkeypatch):
    csv_path = tmp_path / "contributions.csv"
    _write_raw(csv_path, [_filing("1"), _filing("2", entity_type="ind"), _filing("3")])
    with csv_path.open(encoding="utf-8") as handle:
        before = list(csv.DictReader(handle))
    answer = [_filing("1", entity_type="org", contributor_id="C1", contributor_name="CHANGED"), _filing("2")]
    session = Session(Response(200, {"results": answer, "pagination": {}}))
    monkeypatch.setattr(paths, "RAW_FILINGS", csv_path)
    monkeypatch.setattr(pull.requests, "Session", lambda: session)
    monkeypatch.setenv("FEC_API_KEY", "test")
    monkeypatch.setenv("FEC_RPM", "600000")

    pull.fill_source_fields("C00000001", 2026)

    with csv_path.open(encoding="utf-8") as handle:
        after = list(csv.DictReader(handle))
    assert after[0] == {**before[0], "fec_entity_type": "ORG", "fec_contributor_id": "C1"}
    assert after[1:] == before[1:]
    assert session.params_sent[0]["max_date"] == "2026-08-31"


def test_request_starts_are_spaced_also_before_a_retry(monkeypatch):
    clock = iter([1000.0, 1000.0, 1001.0, 1004.0])
    asked = []
    monkeypatch.setattr(pull, "monotonic", lambda: next(clock))
    monkeypatch.setattr(pull, "sleep", asked.append)
    monkeypatch.setattr(pull, "_last_request", float("-inf"))
    session = Session(requests.exceptions.ConnectionError("down"), Response(200, {"results": [1]}))

    assert pull.fetch_page(session, {"api_key": "secret"}, 4.0) == {"results": [1]}
    assert asked == [1, 3.0]


def test_raw_row_keeps_the_date_and_refuses_an_unreadable_amount():
    result = {"contribution_receipt_date": "2026-08-31T00:00:00", "contribution_receipt_amount": "10", "sub_id": 7}
    row = pull.build_raw_row("7", result)
    assert row["sub_id"] == "7" and row["contribution_receipt_date"] == "2026-08-31"
    assert str(row["contribution_receipt_amount"]) == "10"
    assert pull.build_raw_row("7", {"contribution_receipt_amount": 5})["contribution_receipt_date"] is None

    for amount in (None, "", "ten", "NaN", "Infinity"):
        with pytest.raises(ValueError, match="Invalid contribution_receipt_amount for sub_id 7"):
            pull.build_raw_row("7", {"contribution_receipt_amount": amount})


def _filing(sub_id, **fields):
    """Return one FEC API result for this sub_id."""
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
        """Return a new fake session answering the pages."""
        sessions.append(Session(*[Response(200, page) for page in pages]))
        return sessions[-1]

    monkeypatch.setattr(paths, "RAW_FILINGS", csv_path)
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
    row = pull.build_raw_row(
        "5", {"entity_type": "org ", "contributor_id": "C00000935", "contribution_receipt_amount": 1}
    )
    assert (row["fec_entity_type"], row["fec_contributor_id"], row["fec_image_number"]) == ("ORG", "C00000935", "")


def test_pull_stops_before_appending_to_a_raw_file_of_other_columns(tmp_path, monkeypatch):
    (tmp_path / "contributions.csv").write_text("sub_id,contributor_year\n1,2026\n", "utf-8")
    with pytest.raises(pull.PullError, match="other columns"):
        _pull_with_pages(tmp_path, monkeypatch, [])


def test_main_checks_the_committee_and_rounds_the_period(monkeypatch):
    pulled = []
    monkeypatch.setattr(common, "map_committee_names", lambda: {"C00000001": "TEST"})
    monkeypatch.setattr(pull, "pull_committee", lambda committee_id, period: pulled.append((committee_id, period)))

    pull.main(["c00000001", "--period", "2025"])
    pull.main(["C00000001", "--period", "2026"])
    assert pulled == [("C00000001", 2026), ("C00000001", 2026)]
    with pytest.raises(SystemExit):
        pull.main(["C00000002"])


def test_main_exits_1_when_the_pull_cannot_continue(monkeypatch):
    monkeypatch.setattr(common, "map_committee_names", lambda: {"C00000001": "TEST"})
    monkeypatch.delenv("FEC_API_KEY", raising=False)
    monkeypatch.setattr(common, "load_env", lambda: None)
    with pytest.raises(SystemExit) as stopped:
        pull.main(["C00000001"])
    assert stopped.value.code == 1


def test_fetch_page_reports_an_answer_that_is_not_json():
    class NotJson(Response):
        """A response whose body is not JSON."""

        def json(self):
            """Raise as requests does for a body not JSON."""
            raise requests.exceptions.JSONDecodeError("no JSON", "", 0)

    with pytest.raises(pull.PullError, match="invalid JSON"):
        pull.fetch_page(Session(NotJson()), {"api_key": "secret"}, 0)


def test_main_lets_another_error_stop_the_command(monkeypatch):
    def fail(committee_id, period):
        """Raise an unexpected error."""
        raise OSError("disk full")

    monkeypatch.setattr(common, "map_committee_names", lambda: {"C00000001": "TEST"})
    monkeypatch.setattr(common, "load_env", lambda: None)
    monkeypatch.setattr(pull, "pull_committee", fail)
    with pytest.raises(OSError, match="disk full"):
        pull.main(["C00000001"])


def test_saved_ids_are_read_from_a_file_excel_saved_and_from_an_empty_one(tmp_path):
    saved = tmp_path / "contributions.csv"
    _write_raw(saved, [_filing("7"), _filing("8", committee_id="C00000002")], encoding="utf-8-sig")
    assert pull.read_saved_ids(saved, "C00000001", 2026) == {"7"}
    saved.write_text("", "utf-8")
    assert pull.read_saved_ids(saved, "C00000001", 2026) == set()
    assert pull.read_saved_ids(tmp_path / "missing.csv", "C00000001", 2026) == set()


def _write_raw(path, filings, encoding="utf-8"):
    """Write a raw file of these filings."""
    with path.open("w", newline="", encoding=encoding) as handle:
        writer = csv.DictWriter(handle, fieldnames=pull.COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(pull.build_raw_row(filing["sub_id"], filing) for filing in filings)


def _pull_with_pages(tmp_path, monkeypatch, pages):
    """Point the pull at tmp_path and answer with pages."""
    monkeypatch.setattr(paths, "RAW_FILINGS", tmp_path / "contributions.csv")
    monkeypatch.setattr(paths, "REPLACED_FILINGS", tmp_path / "replaced_filings.csv")
    monkeypatch.setattr("fec.paths.RULES_DIR", tmp_path / "rules")
    monkeypatch.setattr(paths, "DONOR_KEYS_CACHE", tmp_path / "donor_keys.csv")
    monkeypatch.setattr(pull.requests, "Session", lambda: Session(*[Response(200, page) for page in pages]))
    monkeypatch.setenv("FEC_API_KEY", "test")
    monkeypatch.setenv("FEC_RPM", "600000")
    pull.pull_committee("C00000001", 2026)


def test_an_amended_filing_replaces_the_saved_one_and_rules_follow_it(tmp_path, monkeypatch):
    _write_raw(tmp_path / "contributions.csv", [_filing(sub_id, transaction_id=f"T{sub_id}") for sub_id in "123"])
    (tmp_path / "rules").mkdir()
    (tmp_path / "rules" / "filing_corrections.csv").write_text("sub_id,note\n2,kept as reviewed\n", encoding="utf-8")
    (tmp_path / "donor_keys.csv").write_text("sub_id,donor_key\n2,abc\n", encoding="utf-8")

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
