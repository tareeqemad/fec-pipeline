"""Check employer evidence without changing the reported work."""

import pandas as pd
import pytest

from fec import common, paths, rules
from fec.clean import work
from fec.database import load
from tests import rule_rows

COMPANY = {
    "name": "EXAMPLE INC",
    "entity_type": "company",
    "source": "https://example.org/registry",
    "reason": "Registered business",
}


def test_empty_employers_are_ignored_before_and_after_csv_roundtrip():
    filings = pd.DataFrame({"contributor_employer": ["", None, "A"], "previous_employer": ["B", "", None]})
    assert common.get_employer_names(filings) == ["A", "B"]


def test_missing_evidence_cannot_publish_a_company_or_office():
    for change in (
        {"source": "unconfirmed"},
        {"address_source": "https://example.org/office"},
        {"verified_address": "123 MAIN ST"},
        {"verified_address": "123 MAIN ST", "address_source": "unconfirmed"},
        {"verified_address": "123 MAIN ST", "address_source": COMPANY["source"], "entity_type": "unknown"},
        {"entity_type": "guess"},
    ):
        with pytest.raises(ValueError):
            rule_rows.rule_rows("employer_decisions.csv", COMPANY | change)


def test_only_the_exact_employer_and_office_receive_evidence():
    row = COMPANY | {"verified_address": "12 MAIN ST STE 2 MIAMI FL 33101", "address_source": COMPANY["source"]}
    decisions = rule_rows.rule_rows("employer_decisions.csv", row)
    offices = pd.DataFrame(
        [["EXAMPLE INC", "12 MAIN ST", "STE 2", "MIAMI", "FL", "33101"]],
        columns=["employer_name", *common.ADDRESS_TABLE_COLUMNS],
    )
    names = ["EXAMPLE", "EXAMPLE INC"]
    result = work.classify_employers(names, offices, decisions)
    assert result["name"].tolist() == names
    assert result["entity_type"].tolist() == ["unknown", "company"]
    assert result["address_source"].tolist() == ["", COMPANY["source"]]
    offices.loc[0, "street_2"] = "STE 3"
    with pytest.raises(ValueError, match="Office changed"):
        work.classify_employers(names, offices, decisions)


def test_all_current_and_previous_employers_have_one_decision():
    filings = pd.read_csv(
        paths.CLEANED_FILINGS,
        usecols=["contributor_employer", "previous_employer"],
        dtype=str,
        keep_default_na=False,
        na_values=[""],
    )
    names = common.get_employer_names(filings)
    decisions = rules.read_rule_rows(paths.EMPLOYER_DECISIONS)
    assert set(names) == {row["name"] for row in decisions}
    offices = common.read_text_csv(paths.CLEANED_OFFICES)
    expected = work.classify_employers(names, offices, decisions)
    pd.testing.assert_frame_equal(common.read_text_csv(paths.CLEANED_EMPLOYERS), expected)


def test_loader_rejects_stale_employer_output(tmp_path, monkeypatch):
    stale = tmp_path / "employers_cleaned.csv"
    employers = common.read_text_csv(paths.CLEANED_EMPLOYERS)
    employers.loc[0, "reason"] = "Outdated decision"
    employers.to_csv(stale, index=False)
    monkeypatch.setattr(paths, "CLEANED_EMPLOYERS", stale)
    with pytest.raises(ValueError, match="Employer decisions or offices are stale"):
        load.read_load_input(rules.read_rules())
