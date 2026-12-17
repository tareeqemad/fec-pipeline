"""Exercise receipt, partition and threshold release gates."""

import pandas as pd
import pytest

from fec import reconcile


@pytest.fixture
def ledger(tmp_path):
    """Build reordered receipts with exact thresholds and one reversal."""
    raw = pd.DataFrame(
        {
            "sub_id": ["01", "02", "03", "04"],
            "transaction_id": ["A", "B", "C", "D"],
            "two_year_transaction_period": "2026",
            "contribution_receipt_date": "2025-01-01",
            "committee_id": ["C00797670", "C00799031", "C00797670", "C00797670"],
            reconcile.AMOUNT: ["99500.00", "500.01", "-0.01", "499.99"],
            "contributor_name": ["DOE, AMY", "DOE, A", "DOE, A", "DOE, ED"],
            "contributor_city": "BOSTON",
            "contributor_state": "MA",
            "contributor_zip": "02110",
        }
    )
    cleaned = raw.assign(
        donor_key=["x", "x", "x", "y"],
        identity_status="confirmed",
        entity_type="INDIVIDUAL",
        recipient_committee=["AIPAC", "UDP", "AIPAC", "AIPAC"],
    )
    raw.to_csv(tmp_path / "raw.csv", index=False)
    cleaned.iloc[::-1].to_csv(tmp_path / "current.csv", index=False)
    return reconcile.read_receipts(tmp_path / "raw.csv", raw=True), reconcile.read_receipts(tmp_path / "current.csv")


def test_signed_split_crosses_both_thresholds(ledger):
    raw, old = ledger
    current = old.copy()
    current.loc[["02", "03"], "donor_key"] = "z"
    report = reconcile.compare(raw, old, current, [])
    assert not report["passed"]
    assert report["ledger_matched"] and report["identity_review_required"]
    assert report["splits"] == {"x": ["x", "z"]}
    assert report["thresholds"]["500"]["entered"] == {"z": 50000}
    assert report["thresholds"]["100000"]["exited"] == {"x": 10000000}


def test_reassignment_joins_even_when_key_count_unchanged(ledger):
    raw, old = ledger
    current = old.copy()
    current.loc["02", "donor_key"] = "y"
    report = reconcile.compare(raw, old, current, [])
    assert not report["passed"]
    assert report["joins"] == {"y": ["x", "y"]}


def test_existing_separations_checked_without_new_join(ledger):
    raw, old = ledger
    anchor = {"action": "separate_filings", "sub_id_a": "01", "sub_id_b": "02"}
    names = dict.fromkeys(["city_a", "city_b", "state_a", "state_b", "zip_a", "zip_b"], "")
    names.update(action="separate", name_a="DOE, AMY", name_b="DOE, A", where="line 1")
    report = reconcile.compare(raw, old, old, [anchor, names])
    assert not report["passed"]
    assert report["separations"]["violations"] == [["01", "02"], ["line 1", "x"]]
    names["zip_a"] = "02111"
    assert not reconcile.compare(raw, old, old, [names])["passed"]
    names.update(city_a="BOSTON", city_b="BOSTON", state_a="MA", state_b="MA")
    assert not reconcile.compare(raw, old, old, [names])["passed"]
    names.update(zip_b="02110")
    assert reconcile.compare(raw, old, old, [names])["passed"]


def test_held_excluded_and_status_change_reported(ledger):
    raw, old = ledger
    current = old.copy()
    current.loc["02", "identity_status"] = "held"
    report = reconcile.compare(raw, old, current, [])
    assert not report["passed"]
    assert report["status_changes"] == {"02": "held"}
    assert report["thresholds"]["100000"]["after"] == 0


@pytest.mark.parametrize("field", reconcile.LEDGER)
def test_each_ledger_field_is_protected(ledger, field):
    raw, old = ledger
    current = old.copy()
    if field == reconcile.AMOUNT:
        current.loc[["01", "02"], field] = old.loc[["02", "01"], field].tolist()
    else:
        current.loc["01", field] = "changed"
    with pytest.raises(ValueError, match=field):
        reconcile.compare(raw, old, current, [])


def test_missing_or_duplicate_receipts_fail(ledger, tmp_path):
    raw, old = ledger
    with pytest.raises(ValueError, match="receipt IDs"):
        reconcile.compare(raw, old.iloc[1:], old, [])
    path = tmp_path / "duplicate.csv"
    pd.concat([old, old]).to_csv(path)
    with pytest.raises(ValueError, match="unique"):
        reconcile.read_receipts(path)


@pytest.mark.parametrize("value", ["", "NaN", "Infinity", "0.001", "100.000000000000000000000000000001"])
def test_invalid_cents_rejected(value):
    with pytest.raises(ValueError):
        reconcile.cents(value)


def test_cli_rejects_incomplete_publication(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(reconcile.publication, "_pending", lambda: tmp_path)
    monkeypatch.setattr("sys.argv", ["fec.reconcile", "--baseline", "missing.csv"])
    with pytest.raises(SystemExit, match="1"):
        reconcile.main()
    assert "Incomplete filing publication" in capsys.readouterr().out


def test_changed_entity_rejected(ledger):
    raw, old = ledger
    current = old.copy()
    current.loc["04", "entity_type"] = "ORGANIZATION"
    report = reconcile.compare(raw, old, current, [])
    assert not report["passed"]
    assert report["entity_changes"] == {"04": "ORGANIZATION"}


def test_renaming_only_requires_review(ledger):
    raw, old = ledger
    assert reconcile.compare(raw, old, old, [])["passed"]
    after = old.assign(donor_key="new-" + old.donor_key)
    report = reconcile.compare(raw, old, after, [])
    assert report["joins"] == report["splits"] == {}
    assert not report["passed"] and report["identity_review_required"]


def test_same_name_rule_requires_distinct_places_in_a_key(ledger):
    raw, old = ledger
    rule = {
        "action": "separate",
        "name_a": "DOE, A",
        "name_b": "DOE, A",
        "city_a": "BOSTON",
        "city_b": "ATLANTA",
        "state_a": "",
        "state_b": "",
        "zip_a": "02110",
        "zip_b": "30305",
        "where": "line 2",
    }
    assert reconcile.compare(raw, old, old, [rule])["passed"]
    raw.loc["03", "contributor_zip"] = "30305"
    assert reconcile.compare(raw, old, old, [rule])["separations"]["violations"] == [["line 2", "x"]]
