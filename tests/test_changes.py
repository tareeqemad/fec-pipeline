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
    # New filings of keyE: one from a new place that shares nothing with the donor's others, one from its home.
    rows.append(_filing("7", "keyE", "ROATH, ROBERT", "SEATTLE", "98101", "9 PINE ST", employer="SEATTLE CO"))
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
    # The new place of ROATH (filing 7) joins on a reviewed merge_names row.
    same_person = {"action": "merge_names", "name_a": "ROATH, ROBERT", "state_a": "MA"}
    report = build_report(_frame(BEFORE), _after(), identity_rules(merge, apart, same_person))
    assert set(report.loc[report["column"].eq("donor_key"), "reviewed"]) == {"yes"}
    stop_on_unreviewed(report)


def test_a_file_compared_with_itself_writes_empty_reports(tmp_path, monkeypatch):
    cleaned = tmp_path / "cleaned.csv"
    _frame(BEFORE).reset_index().to_csv(cleaned, index=False)
    monkeypatch.setattr(changes_pipeline, "CHANGES_CSV", tmp_path / "changes.csv")
    monkeypatch.setattr(changes_pipeline, "CHANGES_SUMMARY_CSV", tmp_path / "changes_summary.csv")
    monkeypatch.setattr(changes_pipeline, "read_identity_rules", IdentityRules)
    monkeypatch.setattr(sys, "argv", ["changes.py", "--base-file", str(cleaned), "--file", str(cleaned)])
    changes_pipeline.main()
    assert pd.read_csv(tmp_path / "changes.csv").empty
    assert pd.read_csv(tmp_path / "changes_summary.csv").empty


def _one_kind(before_rows, after_rows, kind, rules=None):
    report = build_report(_frame(before_rows), _frame(after_rows), rules or IdentityRules())
    return report, _kind(report, kind)


def test_a_split_that_shares_proof_stops():
    # keyC and keyF share the employer ACME LLP: the split needs a reviewed row.
    report = build_report(_frame(BEFORE), _after(), IdentityRules())
    assert list(_kind(report, "split")["reviewed"]) == ["no"]


def test_a_split_kept_apart_for_want_of_proof_waits_for_the_owner():
    before = [
        _filing("1", "keyA", "LEVY, DAN", "BOSTON", "02116", "1 MAIN ST", employer="ACME"),
        _filing("2", "keyA", "LEVY, DAN", "AUSTIN", "78701", "2 OAK ST", employer="ZETA"),
    ]
    after = [dict(before[0]), dict(before[1], donor_key="keyB")]
    report, split = _one_kind(before, after, "split")
    assert list(split["reviewed"]) == ["no shared proof"]
    stop_on_unreviewed(report)


def test_a_key_renamed_passes_unless_a_rule_names_the_old_key():
    before = [_filing("1", "keyA", "LEVY, DAN", "BOSTON", "02116", "1 MAIN ST")]
    after = [dict(before[0], donor_key="keyB")]
    report, renamed = _one_kind(before, after, "renamed")
    assert list(zip(renamed["before"], renamed["after"], renamed["reviewed"])) == [("keyA", "keyB", "")]
    stop_on_unreviewed(report)
    named = identity_rules({"action": "donor_name", "donor_key_a": "keyA", "canonical_name": "LEVY, DAN"})
    report, renamed = _one_kind(before, after, "renamed", named)
    assert list(renamed["reviewed"]) == ["no"]
    with pytest.raises(SystemExit):
        stop_on_unreviewed(report)


def test_a_held_filing_that_joins_an_earlier_donor_stops_like_a_join():
    before = [
        _filing("1", "keyA", "LEVY, DAN", "BOSTON", "02116", "1 MAIN ST"),
        dict(_filing("2", "held1", "LEVY, DAN AND RUTH", "BOSTON", "02116", "1 MAIN ST"), identity_status="held"),
    ]
    after = [dict(before[0]), dict(before[1], donor_key="keyA", identity_status="confirmed")]
    report, joined = _one_kind(before, after, "held to confirmed")
    assert list(zip(joined["before"], joined["after"], joined["reviewed"])) == [("held1", "keyA", "no")]
    with pytest.raises(SystemExit):
        stop_on_unreviewed(report)
    merge = identity_rules({"action": "merge_keys", "donor_key_a": "keyA", "donor_key_b": "held1"})
    report, joined = _one_kind(before, after, "held to confirmed", merge)
    assert list(joined["reviewed"]) == ["yes"]
    # A status change is listed once: not again as a changed value.
    assert _kind(report, "old filing").empty


def test_a_filing_held_now_is_listed_and_does_not_stop():
    before = [
        _filing("1", "keyA", "LEVY, DAN", "BOSTON", "02116", "1 MAIN ST"),
        _filing("2", "keyA", "LEVY, DAN", "BOSTON", "02116", "1 MAIN ST"),
    ]
    after = [dict(before[0]), dict(before[1], donor_key="held1", identity_status="held")]
    report, held = _one_kind(before, after, "confirmed to held")
    assert list(zip(held["before"], held["after"], held["evidence"])) == [("keyA", "held1", "2")]
    stop_on_unreviewed(report)


def test_a_new_filing_joined_without_proof_stops():
    before = [_filing("1", "keyA", "LEVY, DAN", "BOSTON", "02116", "1 MAIN ST")]
    after = [dict(before[0]), _filing("2", "keyA", "LEVY, DAN", "AUSTIN", "78701", "2 OAK ST", employer="ZETA")]
    report, unanchored = _one_kind(before, after, "new filing, no shared street, ZIP or employer")
    assert list(zip(unanchored["after"], unanchored["reviewed"])) == [("2", "no")]
    with pytest.raises(SystemExit):
        stop_on_unreviewed(report)
    # A new filing from a place the donor already filed from joins nothing.
    at_home = [dict(before[0]), _filing("2", "keyA", "LEVY, DAN", "BOSTON", "02116", "9 ELM ST", employer="ZETA")]
    stop_on_unreviewed(build_report(_frame(before), _frame(at_home), IdentityRules()))
