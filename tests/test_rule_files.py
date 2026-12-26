"""Tests of the rule files and their one reader."""

import re
from pathlib import Path

import pytest

from fec import clean
from fec.shared import paths, rules, word_lists
from tests import rule_rows

FEC_INDIVIDUAL_CONTRIBUTIONS = "fec.gov/data/receipts/individual-contributions/"


def test_data_rules_holds_the_expected_files_and_each_reads_without_an_invalid_row():
    assert sorted(path.name for path in Path(paths.RULES_DIR).glob("*.csv")) == sorted(rules.RULE_FILES)
    assert [path.name for path in paths.RULE_FILE_PATHS] == list(rules.RULE_FILES)
    reviewed_rules = clean.read_rules()
    assert (
        reviewed_rules.identity.merges
        and reviewed_rules.work_rules.company_names.aliases
        and len(reviewed_rules.filing_corrections)
    )
    assert reviewed_rules.name_fixes.by_name and reviewed_rules.abroad_filings and reviewed_rules.previous_employers


def test_every_active_merge_has_a_source_link():
    rows = rules.read_rule_rows(paths.IDENTITY_RULES)
    for row in rules.select_action_rows(rows, "merge_keys"):
        if row["review_status"] != "proposed":
            assert re.search(r"https?://[^/\s]+", row["source"]), row["where"]


def test_every_link_to_the_fec_individual_contributions_names_its_period():
    for name in rules.RULE_FILES:
        for row in rules.read_rule_rows(paths.RULES_DIR / name):
            for link in re.findall(r"https?://\S+", " ".join(row.values())):
                if FEC_INDIVIDUAL_CONTRIBUTIONS in link:
                    assert "two_year_transaction_period=" in link, f"{name}: {link}"


def test_a_shown_spelling_changes_only_the_capitals():
    assert all(shown.upper() == written for written, shown in word_lists.get_word_map("display_names").items())


WHOLE_ROWS = {
    "identity_rules.csv": [
        {"action": "merge_keys", "sub_id_a": "1", "sub_id_b": "2"},
        {"action": "separate", "name_a": "KATZ, DAVID", "name_b": "SHATZ, DAVID"},
        {"action": "hold", "sub_id": "3", "group": "JOINT"},
        {"action": "standalone", "sub_id": "9", "group": "SOLO"},
        {"action": "hold_address", "name_a": "DOE, JO", "street_a": "1 MAIN ST", "zip_a": "10001", "group": "G"},
        {"action": "donor_name", "anchor_sub_id": "4", "canonical_name": "DOE, JOHN"},
        {"action": "name_fix", "sub_id": "5", "canonical_name": "DOE, JANE"},
    ],
    "address_rules.csv": [
        {"action": "fix", "match_street": "1 MAIN", "match_state": "NY", "street": "1 MAIN ST"},
        {"action": "left_as_filed", "street": "FAIRWAY DR", "zip": "06903"},
        {"action": "foreign", "match_sub_id": "6"},
    ],
    "employer_rules.csv": [{"action": "spelling", "variant": "GOOGLE LLC", "canonical": "GOOGLE"}],
    "filing_corrections.csv": [{"sub_id": "7", "previous_employer": "ACME"}],
    "committee_rules.csv": [
        {
            "action": role,
            "sub_id": "1",
            "transaction_id": "A",
            "recipient_id": "C00123456",
            "date": "2022-02-10",
            "amount": "1.00",
            "committee_id": "C00000001",
            "evidence_id": "2",
        }
        for role in ("payer", "destination")
    ],
    "occupations.csv": [{"text": "LAWYER", "category": "LEGAL"}],
}


# Return a rule row with every cell its action needs.
def _whole(name: str, row: dict) -> dict:
    needs_review = name == "identity_rules.csv" and row["action"] != "name_fix"
    return (rule_rows.REVIEWED if needs_review else {}) | row | {"source": "test"}


@pytest.mark.parametrize("name", rules.RULE_FILES)
def test_each_action_reads_whole_and_stops_without_a_cell_it_fills(name):
    rows = [_whole(name, row) for row in WHOLE_ROWS[name]]
    assert len(rule_rows.rule_rows(name, *rows)) == len(rows)
    for row in rows:
        for column in [*rules.RULE_FILES[name][1][row.get("action", "")].fills, "source"]:
            with pytest.raises(ValueError, match=f"leaves empty: {column}"):
                rule_rows.rule_rows(name, row | {column: ""})


@pytest.mark.parametrize("name", rules.RULE_FILES)
def test_a_case_decided_twice_stops_the_run(name):
    row = _whole(name, WHOLE_ROWS[name][0])
    with pytest.raises(ValueError, match="line 3 decides the case of line 2 again"):
        rule_rows.rule_rows(name, row, row | {"source": "another source"})


def test_an_unknown_action_or_value_stops_the_run():
    with pytest.raises(ValueError, match="unknown action 'merge'"):
        rule_rows.rule_rows(
            "identity_rules.csv",
            _whole("identity_rules.csv", WHOLE_ROWS["identity_rules.csv"][0]) | {"action": "merge"},
        )
    with pytest.raises(ValueError, match="unknown review_status"):
        rule_rows.rule_rows(
            "identity_rules.csv",
            _whole("identity_rules.csv", WHOLE_ROWS["identity_rules.csv"][0]) | {"review_status": "guess"},
        )
    with pytest.raises(ValueError, match="unknown category"):
        rule_rows.rule_rows("occupations.csv", {"text": "LAWYER", "category": "LAWYERS", "source": "test"})
    with pytest.raises(ValueError, match="unknown status"):
        rule_rows.rule_rows("occupations.csv", {"text": "MYSELF", "status": "SELF", "source": "test"})
    with pytest.raises(ValueError, match="no occupation, status or category"):
        rule_rows.rule_rows("occupations.csv", {"text": "LAWYER", "source": "test"})


def test_a_file_with_other_columns_stops_the_run(tmp_path):
    (tmp_path / "filing_corrections.csv").write_text("sub_id,previous_employer,source\n1,ACME,test\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"filing_corrections\.csv has the columns"):
        rules.read_rule_rows(tmp_path / "filing_corrections.csv")
