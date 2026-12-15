"""Tests of the five files of data/rules and of their one reader (fec.rules.read_rule_rows).

The first tests read the reviewed files on purpose. A code test never does: it writes its own rows (tests/rule_rows.py).
"""

import re
from pathlib import Path

import pytest

from fec.common.settings import RULES_DIR
from fec.common.words import word_map
from fec.rules import RULE_FILES, read_rule_rows, read_rules
from tests.rule_rows import rule_rows

FEC_INDIVIDUAL_CONTRIBUTIONS = "fec.gov/data/receipts/individual-contributions/"


def test_data_rules_holds_the_five_files_and_each_reads_without_an_invalid_row():
    assert sorted(path.name for path in Path(RULES_DIR).glob("*.csv")) == sorted(RULE_FILES)
    # read_rule_rows stops on a row without its fields or source, an unknown action or value, or a case decided twice;
    # read_rules on two rows that contradict each other.
    for name in RULE_FILES:
        assert read_rule_rows(name)
    rules = read_rules()
    assert rules.identity.merges and rules.work.company_names.aliases and len(rules.filing_corrections)
    assert rules.contributor_names["exact_name"] and rules.foreign_filings and rules.previous_employers


def test_every_link_to_the_fec_individual_contributions_names_its_period():
    # With no two_year_transaction_period the page searches every year and can time out (CLAUDE.md).
    for name in RULE_FILES:
        for row in read_rule_rows(name):
            for link in re.findall(r"https?://\S+", " ".join(row.values())):
                if FEC_INDIVIDUAL_CONTRIBUTIONS in link:
                    assert "two_year_transaction_period=" in link, f"{name}: {link}"


def test_a_shown_spelling_changes_only_the_capitals():
    # display_names says how a word is shown (ActBlue, MacArthur); it adds no word the filing does not have.
    assert all(shown.upper() == written for written, shown in word_map("display_names").items())


# One whole row of each action of each file: the reader takes it, and stops when a cell it needs is emptied.
WHOLE_ROWS = {
    "identity_rules.csv": [
        {"action": "merge_keys", "sub_id_a": "1", "sub_id_b": "2"},
        {"action": "separate", "name_a": "KATZ, DAVID", "name_b": "SHATZ, DAVID"},
        {"action": "hold", "sub_id": "3", "group": "JOINT"},
        {"action": "hold_address", "name_a": "DOE, JO", "street_a": "1 MAIN ST", "zip_a": "10001", "group": "G"},
        {"action": "donor_name", "anchor_sub_id": "4", "canonical_name": "DOE, JOHN"},
        {"action": "name_fix", "sub_id": "5", "canonical_name": "DOE, JANE"},
        {"action": "entity_type", "name_a": "HDS HERCULES", "entity_type": "ORGANIZATION"},
    ],
    "address_rules.csv": [
        {"action": "fix", "match_street": "1 MAIN", "match_state": "NY", "street": "1 MAIN ST"},
        {"action": "left_as_filed", "street": "FAIRWAY DR", "zip": "06903"},
        {"action": "foreign", "match_sub_id": "6"},
    ],
    "employer_rules.csv": [{"action": "spelling", "variant": "GOOGLE LLC", "canonical": "GOOGLE"}],
    "filing_corrections.csv": [{"sub_id": "7", "previous_employer": "ACME"}],
    "occupations.csv": [{"text": "LAWYER", "category": "LEGAL"}],
}
REVIEWED = {"review_status": "verified_fec", "reviewed_at": "2026-01-01"}


def _whole(name: str, row: dict) -> dict:
    needs_review = name == "identity_rules.csv" and row["action"] not in ("name_fix", "entity_type")
    return (REVIEWED if needs_review else {}) | row | {"source": "test"}


@pytest.mark.parametrize("name", RULE_FILES)
def test_each_action_reads_whole_and_stops_without_a_cell_it_fills(name):
    rows = [_whole(name, row) for row in WHOLE_ROWS[name]]
    assert len(rule_rows(name, *rows)) == len(rows)
    for row in rows:
        for column in [*RULE_FILES[name][1][row.get("action", "")].fills.split(), "source"]:
            with pytest.raises(ValueError, match=f"leaves empty: {column}"):
                rule_rows(name, row | {column: ""})


@pytest.mark.parametrize("name", RULE_FILES)
def test_a_case_decided_twice_stops_the_run(name):
    row = _whole(name, WHOLE_ROWS[name][0])
    with pytest.raises(ValueError, match="line 3 decides the case of line 2 again"):
        rule_rows(name, row, row | {"source": "another source"})


def test_an_unknown_action_or_value_stops_the_run():
    with pytest.raises(ValueError, match="unknown action 'merge'"):
        rule_rows(
            "identity_rules.csv",
            _whole("identity_rules.csv", WHOLE_ROWS["identity_rules.csv"][0]) | {"action": "merge"},
        )
    with pytest.raises(ValueError, match="unknown review_status"):
        rule_rows(
            "identity_rules.csv",
            _whole("identity_rules.csv", WHOLE_ROWS["identity_rules.csv"][0]) | {"review_status": "guess"},
        )
    with pytest.raises(ValueError, match="unknown category"):
        rule_rows("occupations.csv", {"text": "LAWYER", "category": "LAWYERS", "source": "test"})
    with pytest.raises(ValueError, match="unknown status"):
        rule_rows("occupations.csv", {"text": "MYSELF", "status": "SELF", "source": "test"})
    with pytest.raises(ValueError, match="no occupation, status or category"):
        rule_rows("occupations.csv", {"text": "LAWYER", "source": "test"})


def test_a_file_with_other_columns_stops_the_run(tmp_path):
    (tmp_path / "filing_corrections.csv").write_text("sub_id,previous_employer,source\n1,ACME,test\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"filing_corrections\.csv has the columns"):
        read_rule_rows("filing_corrections.csv", tmp_path)
