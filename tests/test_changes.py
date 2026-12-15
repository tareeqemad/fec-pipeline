"""Tests of the changes report: identity joins and splits, removed, changed and new filings, and the stop."""

import sys

import pandas as pd
import pytest

from fec.changes import pipeline as changes_pipeline
from fec.changes.pipeline import build_report, stop_on_unreviewed
from fec.matching.identity_rules import IdentityRules
from tests.rule_rows import identity_rules


def _filing(sub_id, key, name, city, zip5, street, employer="ACME LLP", amount="100.0"):
    return {
        "sub_id": sub_id,
        "recipient_committee": "AIPAC",
        "donor_key": key,
        "identity_status": "confirmed",
        "entity_type": "INDIVIDUAL",
        "contributor_name": name,
        "contributor_street_1": street,
        "contributor_city": city,
        "contributor_state": "MA",
        "contributor_zip": zip5,
        "contributor_employer": employer,
        "employer_status": "active",
        "contribution_receipt_amount": amount,
    }


def _frame(rows):
    return pd.DataFrame(rows).set_index("sub_id")


BEFORE = [
    # Two donors that a later run joins.
    _filing("1", "keyA", "HABER, ROBERT", "BROOKLINE", "02445", "120 SEAVER ST"),
    _filing("2", "keyB", "HABER, ROBERT", "WELLESLEY", "02482", "36 RIDGE HILL FARM RD"),
    # One donor that a later run splits.
    _filing("3", "keyC", "FRIEDMAN, HOWARD", "BALTIMORE", "21209", "6201 GREEN MEADOW WAY"),
    _filing("4", "keyC", "FRIEDMAN, HOWARD", "PIKESVILLE", "21282", "PO BOX 32196"),
    # A filing the FEC replaced.
    _filing("5", "keyD", "COHEN, NEIL", "BOSTON", "02116", "1 MAIN ST"),
    # A donor whose shown name changes.
    _filing("6", "keyE", "ROATH, BOB", "NEWTON", "02459", "5 ELM ST"),
]


def _after():
    rows = [dict(row) for row in BEFORE if row["sub_id"] != "5"]
    rows[1]["donor_key"] = "keyA"
    rows[3]["donor_key"] = "keyF"
    rows[4]["contributor_name"] = "ROATH, ROBERT"
    # New filings of keyE: one shares nothing with the earlier filing, one shares the ZIP.
    rows.append(_filing("7", "keyE", "ROATH, ROBERT", "SEATTLE", "98101", "9 PINE ST", employer="OTHER CO"))
    rows.append(_filing("8", "keyE", "ROATH, ROBERT", "NEWTON", "02459", "7 OAK ST", employer="OTHER CO"))
    # A new donor.
    rows.append(_filing("9", "keyG", "KATZ, ANDREW", "ANDOVER", "01810", "3 HILL RD"))
    return _frame(rows)


def _kind(report, kind):
    return report[report["kind"].eq(kind)]


def test_a_join_of_earlier_keys_lists_both_sides():
    report = build_report(_frame(BEFORE), _after(), IdentityRules())
    joined = _kind(report, "joined")
    assert list(joined["before"]) == ["keyA + keyB"]
    assert "WELLESLEY MA 02482" in joined["evidence"].iloc[0]
    assert "BROOKLINE MA 02445" in joined["evidence"].iloc[0]
    assert list(joined["reviewed"]) == ["no"]


def test_a_split_of_an_earlier_key_lists_both_keys_now():
    split = _kind(build_report(_frame(BEFORE), _after(), IdentityRules()), "split")
    assert list(split["donor_key"]) == ["keyC"]
    assert list(split["after"]) == ["keyC + keyF"]
    assert list(split["reviewed"]) == ["no"]


def test_a_removed_filing_is_listed_by_its_donor():
    removed = _kind(build_report(_frame(BEFORE), _after(), IdentityRules()), "removed")
    assert list(removed["donor_key"]) == ["keyD"]
    assert list(removed["evidence"]) == ["5"]


def test_a_renamed_donor_is_one_row_per_column_and_change():
    changed = _kind(build_report(_frame(BEFORE), _after(), IdentityRules()), "old filing")
    renamed = changed[changed["column"].eq("contributor_name")]
    assert list(zip(renamed["before"], renamed["after"])) == [("ROATH, BOB", "ROATH, ROBERT")]


def test_a_new_filing_of_an_earlier_donor_with_no_shared_street_zip_or_employer_is_listed():
    unanchored = _kind(
        build_report(_frame(BEFORE), _after(), IdentityRules()), "new filing, no shared street, ZIP or employer"
    )
    assert list(unanchored["after"]) == ["7"]


def test_new_filings_and_new_donors_are_summed_per_committee():
    report = build_report(_frame(BEFORE), _after(), IdentityRules())
    assert list(_kind(report, "new filings of earlier donors")["filings"]) == [2]
    assert list(_kind(report, "new donors")["filings"]) == [1]


def test_an_unreviewed_identity_change_stops():
    with pytest.raises(SystemExit):
        stop_on_unreviewed(build_report(_frame(BEFORE), _after(), IdentityRules()))


def test_reviewed_rows_let_the_identity_changes_pass():
    merge = {"action": "merge_keys", "donor_key_a": "keyA", "donor_key_b": "keyB"}
    apart = {"action": "separate", "name_a": "FRIEDMAN, HOWARD", "name_b": "FRIEDMAN, HOWARD"}
    apart |= {"city_a": "BALTIMORE", "state_a": "MA", "city_b": "PIKESVILLE", "state_b": "MA"}
    report = build_report(_frame(BEFORE), _after(), identity_rules(merge, apart))
    assert set(report.loc[report["column"].eq("donor_key"), "reviewed"]) == {"yes"}
    stop_on_unreviewed(report)


def test_a_file_compared_with_itself_writes_empty_reports(tmp_path, monkeypatch):
    cleaned = tmp_path / "cleaned.csv"
    _frame(BEFORE).reset_index().to_csv(cleaned, index=False)
    monkeypatch.setattr(changes_pipeline, "CHANGES_CSV", tmp_path / "changes.csv")
    monkeypatch.setattr(changes_pipeline, "SUMMARY_CSV", tmp_path / "changes_summary.csv")
    monkeypatch.setattr(changes_pipeline, "read_identity_rules", IdentityRules)
    monkeypatch.setattr(sys, "argv", ["changes.py", "--base-file", str(cleaned), "--file", str(cleaned)])
    changes_pipeline.main()
    assert pd.read_csv(tmp_path / "changes.csv").empty
    assert pd.read_csv(tmp_path / "changes_summary.csv").empty


def test_a_split_kept_apart_for_want_of_proof_waits_for_the_owner():
    from fec.changes.compare import is_proposed_split

    pairs = {frozenset(("a", "b")), frozenset(("b", "c"))}
    # The proposals link all three keys: the split is the rule's, not an unreviewed change.
    assert is_proposed_split(["a", "b", "c"], pairs)
    # A key no proposal links to the others needs a reviewed row.
    assert not is_proposed_split(["a", "b", "d"], pairs)
