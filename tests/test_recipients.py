"""Exercise evidence without permitting automatic household merges."""

import pytest

from fec import common, paths
from fec.match import recipients


def _example():
    """Make two distinct transfers to one candidate."""
    sources = []
    records = []
    for sid, day, amount, total in [("1", "2024-01-10", "100.01", "100.01"), ("2", "2024-01-17", "200.02", "300.03")]:
        row = {
            "contributor_name": "DOE, JAMIE",
            "contributor_last_name": "DOE",
            "contributor_zip": "021101234",
            "contributor_street_1": "21 MAIN ST",
            "contributor_street_2": "",
            "contributor_state": "MA",
            "contributor_employer": "ACME",
            "two_year_transaction_period": "2024",
            "contribution_receipt_date": day,
            "contribution_receipt_amount": amount,
        }
        sources.append(row | {"sub_id": sid, "committee_id": recipients.CONDUIT, "fec_contributor_id": "C12345678"})
        records.append(
            row
            | {
                "sub_id": "9" + sid,
                "entity_type": "IND",
                "receipt_type": "15E",
                "conduit_committee_id": "",
                "committee_id": "C12345678",
                "election_type": "P2024",
                "contributor_aggregate_ytd": total,
                "image_number": sid,
            }
        )
    return sources, records


def _report(rows, records):
    """Produce evidence independently of the order of filings."""
    owners = {"1": "one", "2": "two"}
    matched = recipients.pair_receipts(rows, owners, records)
    return [dict(zip(recipients.FIELDS, line, strict=True)) for line in recipients.evidence(matched, owners, rows)]


def test_decimal_aggregate_is_review_evidence_only():
    rows, records = _example()
    report = _report(rows, records)
    assert report == _report(rows[::-1], records[::-1] + records)
    assert [row["reason"] for row in report] == ["aggregate"]
    assert (report[0]["recipient_a"], report[0]["recipient_b"]) == ("91", "92")
    assert (rows, records) == _example()


@pytest.mark.parametrize(
    "change",
    [
        {"election_type": "G2024"},
        {"election_type": ""},
        {"contributor_aggregate_ytd": "300.04"},
        {"contributor_aggregate_ytd": ""},
        {"contribution_receipt_date": "2024-01-10"},
        {"committee_id": "C12345679"},
        {"two_year_transaction_period": "2026"},
        {"contribution_receipt_amount": "-200.02"},
        {"contributor_zip": "02111"},
        {"conduit_committee_id": "C12345679"},
        {"receipt_type": "15"},
        {"entity_type": "ORG"},
    ],
)
def test_incompatible_records_cannot_establish_continuity(change):
    rows, records = _example()
    records[1].update(change)
    for key in ("two_year_transaction_period", "contribution_receipt_date", "contribution_receipt_amount"):
        rows[1][key] = records[1][key]
    rows[1]["fec_contributor_id"] = records[1]["committee_id"]
    assert all(row["reason"] != "aggregate" for row in _report(rows, records))


def test_ambiguous_transfer_including_held_sender_is_excluded():
    rows, records = _example()
    assert not _report([*rows, rows[1] | {"sub_id": "3"}], records)
    assert not _report(rows, [*records, records[1] | {"sub_id": "93"}])
    with pytest.raises(ValueError, match="conflicting"):
        _report(rows, [*records, records[1] | {"contributor_name": "DOE, PAT"}])


def test_reversed_given_names_remain_review_only():
    rows, records = _example()
    rows[0]["contributor_name"] = "DOE, STEVE MARVIN"
    rows[1]["contributor_name"] = records[0]["contributor_name"] = "DOE, MARVIN"
    report = _report(rows, records[:1])
    assert [r["reason"] for r in report] == ["recipient_to_source"]
    assert report[0]["recipient_b"] == ""
    assert not _report(rows, [])


def test_intervening_receipt_prevents_false_aggregate():
    rows, records = _example()
    middle = records[0] | {
        "sub_id": "93",
        "contribution_receipt_date": "2024-01-13",
        "contributor_aggregate_ytd": "125.01",
    }
    rows.append(rows[0] | {"sub_id": "3", "contribution_receipt_date": "2024-01-13"})
    owners = {"1": "one", "2": "two", "3": "one"}
    matches = recipients.pair_receipts(rows, owners, [*records, middle])
    assert all(line[0] != "aggregate" for line in recipients.evidence(matches, owners, rows))


def test_reviewed_move_has_two_running_totals_and_a_third_committee():
    sample = common.read_text_csv(paths.PROJECT_ROOT / "tests/fixtures/golden_raw.csv")
    source = sample.loc[sample.contributor_name.eq("SCHUFFLER, MICHAEL")]
    before = source.assign(donor_key=source.contributor_street_1, identity_status="confirmed", entity_type="INDIVIDUAL")
    report = recipients.review(source, before)
    cumulative = report.loc[report.reason.eq("aggregate")]
    assert set(cumulative.committee_a) == {"C00459099", "C00652628"}
    assert set(cumulative.election) == {"P2026"}
    assert set(cumulative.recipient_b) == {"4120820261732832093", "4111020261657410257"}
    assert "4080520261555590928" in report.loc[report.reason.eq("recipient_to_source"), "recipient_a"].values
