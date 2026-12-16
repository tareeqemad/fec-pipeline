"""Tests of the changes report and its stop."""

import sys

import pandas as pd
import pytest

from fec import changes, paths, rules
from fec.match import keys
from tests import rule_rows


def _filing(sub_id, key, name, city, zip5, street, employer="ACME LLP", amount="100.0"):
    """Return one cleaned filing row."""
    last, _, first = name.partition(", ")
    return {
        "sub_id": sub_id,
        "recipient_committee": "AIPAC",
        "donor_key": key,
        "entity_type": "INDIVIDUAL",
        "contributor_first_name": first,
        "contributor_last_name": last,
        "contributor_street_1": street,
        "contributor_city": city,
        "contributor_state": "MA",
        "contributor_zip": zip5,
        "contributor_employer": employer,
        "employer_status": "",
        "contribution_receipt_amount": amount,
    }


def _frame(rows):
    """Return rows as a cleaned frame."""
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
    """Return the later file: joins, splits, renames, new filings."""
    rows = [dict(row) for row in BEFORE if row["sub_id"] != "5"]
    rows[1]["donor_key"] = "keyA"
    rows[3]["donor_key"] = "keyF"
    rows[4]["contributor_first_name"] = "ROBERT"
    rows.append(_filing("7", "keyE", "ROATH, ROBERT", "SEATTLE", "98101", "9 PINE ST", employer="SEATTLE CO"))
    rows.append(_filing("8", "keyE", "ROATH, ROBERT", "NEWTON", "02459", "7 OAK ST", employer="OTHER CO"))
    rows.append(_filing("9", "keyG", "KATZ, ANDREW", "ANDOVER", "01810", "3 HILL RD"))
    return _frame(rows)


def _report():
    """Return the report of the later file, with no rows."""
    return changes.build_report(_frame(BEFORE), _after(), keys.IdentityRules())


def _kind(report, kind):
    """Return the report rows of one kind."""
    return report[report["kind"].eq(kind)]


def test_a_join_of_earlier_keys_lists_both_sides():
    joined = _kind(_report(), "joined")
    assert list(joined["before"]) == ["keyA + keyB"]
    assert "WELLESLEY MA 02482" in joined["evidence"].iloc[0]
    assert "BROOKLINE MA 02445" in joined["evidence"].iloc[0]
    assert list(joined["reviewed"]) == ["no"]


def test_a_split_of_an_earlier_key_lists_both_keys_now():
    split = _kind(_report(), "split")
    assert list(split["donor_key"]) == ["keyC"]
    assert list(split["after"]) == ["keyC + keyF"]
    assert list(split["reviewed"]) == ["no"]


def test_a_removed_filing_is_listed_by_its_donor():
    removed = _kind(_report(), "removed")
    assert list(removed["donor_key"]) == ["keyD"]
    assert list(removed["evidence"]) == ["5"]


def test_a_renamed_donor_is_one_row_per_column_and_change():
    changed = _kind(_report(), "old filing")
    renamed = changed[changed["column"].eq("contributor_first_name")]
    assert list(zip(renamed["name"], renamed["before"], renamed["after"])) == [("ROATH, ROBERT", "BOB", "ROBERT")]


def test_a_new_filing_of_an_earlier_donor_with_no_shared_street_zip_or_employer_is_listed():
    unanchored = _kind(
        _report(),
        "new filing, no shared street, ZIP or employer",
    )
    assert list(unanchored["after"]) == ["7"]


def test_new_filings_and_new_donors_are_summed_per_committee():
    report = _report()
    assert list(_kind(report, "new filings of earlier donors")["filings"]) == [2]
    assert list(_kind(report, "new donors")["filings"]) == [1]


def test_an_unreviewed_identity_change_stops():
    with pytest.raises(SystemExit):
        changes.stop_on_unreviewed(_report())


def test_reviewed_rows_let_the_identity_changes_pass():
    merge = {"action": "merge_keys", "sub_id_a": "1", "sub_id_b": "2"}
    apart = {"action": "separate", "name_a": "FRIEDMAN, HOWARD", "name_b": "FRIEDMAN, HOWARD"}
    apart |= {"city_a": "BALTIMORE", "state_a": "MA", "city_b": "PIKESVILLE", "state_b": "MA"}
    same_person = {"action": "merge_keys", "sub_id_a": "6", "sub_id_b": "7"}
    report = changes.build_report(_frame(BEFORE), _after(), rule_rows.identity_rules(merge, apart, same_person))
    assert set(report.loc[report["column"].eq("donor_key"), "reviewed"]) == {"yes"}
    changes.stop_on_unreviewed(report)


def test_a_file_compared_with_itself_writes_empty_reports(tmp_path, monkeypatch):
    cleaned = tmp_path / "cleaned.csv"
    _frame(BEFORE).reset_index().to_csv(cleaned, index=False)
    monkeypatch.setattr(paths, "CHANGES_REPORT", tmp_path / "changes.csv")
    monkeypatch.setattr(paths, "CHANGES_SUMMARY_REPORT", tmp_path / "changes_summary.csv")
    monkeypatch.setattr(rules, "read_rule_rows", lambda _name: [])
    monkeypatch.setattr(sys, "argv", ["changes.py", "--base-file", str(cleaned), "--file", str(cleaned)])
    changes.main()
    assert pd.read_csv(tmp_path / "changes.csv").empty
    assert pd.read_csv(tmp_path / "changes_summary.csv").empty


def _one_kind(before_rows, after_rows, kind, reviewed_rules=None):
    """Build the report and return it and one kind."""
    report = changes.build_report(_frame(before_rows), _frame(after_rows), reviewed_rules or keys.IdentityRules())
    return report, _kind(report, kind)


def test_a_split_kept_apart_for_want_of_proof_waits_for_the_owner():
    before = [
        _filing("1", "keyA", "LEVY, DAN", "BOSTON", "02116", "1 MAIN ST", employer="ACME"),
        _filing("2", "keyA", "LEVY, DAN", "AUSTIN", "78701", "2 OAK ST", employer="ZETA"),
    ]
    after = [dict(before[0]), dict(before[1], donor_key="keyB")]
    report, split = _one_kind(before, after, "split")
    assert list(split["reviewed"]) == ["no shared proof"]
    changes.stop_on_unreviewed(report)


def test_a_key_renamed_passes_even_when_a_rule_names_the_donor():
    before = [_filing("1", "keyA", "LEVY, DAN", "BOSTON", "02116", "1 MAIN ST")]
    after = [dict(before[0], donor_key="keyB")]
    named = rule_rows.identity_rules({"action": "donor_name", "anchor_sub_id": "1", "canonical_name": "LEVY, DAN"})
    report, renamed = _one_kind(before, after, "renamed", named)
    assert list(zip(renamed["before"], renamed["after"], renamed["reviewed"])) == [("keyA", "keyB", "")]
    changes.stop_on_unreviewed(report)


HELD_KEY = keys.build_hold_key("LEVY")
HOLD_ROW = {"action": "hold", "sub_id": "2", "group": "LEVY"}


def test_a_held_filing_whose_hold_row_stays_and_that_joins_a_donor_stops_like_a_join():
    before = [
        _filing("1", "keyA", "LEVY, DAN", "BOSTON", "02116", "1 MAIN ST"),
        _filing("2", HELD_KEY, "LEVY, DAN AND RUTH", "BOSTON", "02116", "1 MAIN ST"),
    ]
    after = [dict(before[0]), dict(before[1], donor_key="keyA")]
    report, joined = _one_kind(before, after, "held to confirmed", rule_rows.identity_rules(HOLD_ROW))
    assert list(zip(joined["before"], joined["after"], joined["reviewed"])) == [(HELD_KEY, "keyA", "no")]
    with pytest.raises(SystemExit):
        changes.stop_on_unreviewed(report)
    merge = {"action": "merge_keys", "sub_id_a": "1", "sub_id_b": "2"}
    report, joined = _one_kind(before, after, "held to confirmed", rule_rows.identity_rules(HOLD_ROW, merge))
    assert list(joined["reviewed"]) == ["yes"]
    assert _kind(report, "old filing").empty


def test_a_filing_released_from_its_hold_row_that_joins_a_donor_stops_as_a_join():
    before = [
        _filing("1", "keyA", "LEVY, DAN", "BOSTON", "02116", "1 MAIN ST"),
        _filing("2", HELD_KEY, "LEVY, DAN", "BOSTON", "02116", "1 MAIN ST"),
    ]
    after = [dict(before[0]), dict(before[1], donor_key="keyA")]
    report, joined = _one_kind(before, after, "joined")
    assert list(zip(joined["before"], joined["reviewed"])) == [(f"{HELD_KEY} + keyA", "no")]
    with pytest.raises(SystemExit):
        changes.stop_on_unreviewed(report)


def test_a_filing_held_now_is_listed_and_does_not_stop():
    before = [
        _filing("1", "keyA", "LEVY, DAN", "BOSTON", "02116", "1 MAIN ST"),
        _filing("2", "keyA", "LEVY, DAN", "BOSTON", "02116", "1 MAIN ST"),
    ]
    after = [dict(before[0]), dict(before[1], donor_key=HELD_KEY)]
    report, held = _one_kind(before, after, "confirmed to held", rule_rows.identity_rules(HOLD_ROW))
    assert list(zip(held["before"], held["after"], held["evidence"])) == [("keyA", HELD_KEY, "2")]
    changes.stop_on_unreviewed(report)


def test_a_new_filing_joined_without_proof_stops():
    before = [_filing("1", "keyA", "LEVY, DAN", "BOSTON", "02116", "1 MAIN ST")]
    after = [dict(before[0]), _filing("2", "keyA", "LEVY, DAN", "AUSTIN", "78701", "2 OAK ST", employer="ZETA")]
    report, unanchored = _one_kind(before, after, "new filing, no shared street, ZIP or employer")
    assert list(zip(unanchored["after"], unanchored["reviewed"])) == [("2", "no")]
    with pytest.raises(SystemExit):
        changes.stop_on_unreviewed(report)
    at_home = [dict(before[0]), _filing("2", "keyA", "LEVY, DAN", "BOSTON", "02116", "9 ELM ST", employer="ZETA")]
    changes.stop_on_unreviewed(changes.build_report(_frame(before), _frame(at_home), keys.IdentityRules()))
