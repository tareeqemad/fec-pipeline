"""Each quality gate fails on one filing that breaks it, and passes on a filing that breaks nothing."""

import dataclasses

import pandas as pd
import pytest

from fec.cleaning.quality_gates import run_quality_gates
from tests.rule_rows import filing_corrections, no_rules, work

GOOD_FILING = {
    "sub_id": "1001",
    "transaction_id": "T1001",
    "two_year_transaction_period": "2026",
    "recipient_committee": "AIPAC",
    "donor_key": "a1b2c3d4e5f6",
    "identity_status": "confirmed",
    "entity_type": "INDIVIDUAL",
    "contributor_name": "SMITH, JANE",
    "contributor_first_name": "JANE",
    "contributor_last_name": "SMITH",
    "contributor_street_1": "1 MAIN ST",
    "contributor_street_2": "",
    "contributor_city": "CHICAGO",
    "contributor_state": "IL",
    "contributor_zip": "60601",
    "contributor_employer": "ACME CORP",
    "contributor_occupation": "LAWYER",
    "occupation_category": "LEGAL",
    "contribution_receipt_date": "2026-01-05",
    "contribution_receipt_amount": "100.00",
    "previous_employer": "",
    "employer_status": "active",
}

# For each check, the cells of a second filing that break it, and only it or checks that follow from it.
BREAKING = {
    "no text column holds the word NAN": {"contributor_city": "NAN"},
    "every contribution has a readable amount": {"contribution_receipt_amount": "ONE HUNDRED"},
    "every occupation category is a known one": {"occupation_category": "LAWYERING"},
    "the occupation category is the reviewed one": {"occupation_category": "OTHER"},
    "the employer box names a company only on an active or self-employed filing": {"employer_status": "not_employed"},
    "an active filing names its company": {"contributor_employer": ""},
    "only a retired filing has a previous employer": {"previous_employer": "ACME CORP"},
    "an employer or previous employer is not a work status or no answer": {"contributor_employer": "N/A"},
    "sub_id is a number": {"sub_id": "10O2"},
    "sub_id is unique": {"sub_id": "1001"},
    "transaction_id is unique": {"transaction_id": "T1001"},
    "every contribution has a readable date": {"contribution_receipt_date": "JANUARY"},
    "no contribution is dated more than 60 days ahead": {"contribution_receipt_date": "2099-01-05"},
    "every two-year period is a number": {"two_year_transaction_period": "TWENTY"},
    "every filing has a donor key": {"donor_key": ""},
    "the identity status is confirmed or held": {"identity_status": "unresolved"},
    "the recipient is a committee of data/reference/committees.csv": {"recipient_committee": "NO SUCH PAC"},
    "the ZIP belongs to the state": {"contributor_zip": "10001"},
    "no street is an email address": {"contributor_street_1": "JANE@EXAMPLE.COM"},
    "no name holds ` ; [ ] or @": {"contributor_first_name": "JA;NE"},
    "a RETIRED category is a retired filing": {"occupation_category": "RETIRED", "contributor_occupation": "RETIRED"},
    "the surname NULL is kept": {"contributor_name": "NULL, JANE", "contributor_last_name": ""},
}


def _rules():
    # LAWYER is LEGAL in the table; filing 1001 has no reviewed category, so the table decides.
    rules = no_rules()
    return dataclasses.replace(
        rules, work=work(categories={"LAWYER": "LEGAL"}), filing_corrections=filing_corrections()
    )


def _filings(*changes: dict) -> pd.DataFrame:
    rows = [GOOD_FILING] + [
        GOOD_FILING | {"sub_id": f"{2001 + number}", "transaction_id": f"T{2001 + number}"} | change
        for number, change in enumerate(changes)
    ]
    return pd.DataFrame(rows)


def test_a_filing_that_breaks_nothing_passes_every_check(tmp_path):
    result = run_quality_gates(_filings({}), _rules(), rules_dir=tmp_path)
    assert result["issues"] == []
    assert set(result["checks"]) == set(BREAKING) | {"every sub_id a rule names is a filing"}


@pytest.mark.parametrize("must_hold", list(BREAKING))
def test_each_check_fails_on_the_filing_that_breaks_it(must_hold, tmp_path):
    result = run_quality_gates(_filings(BREAKING[must_hold]), _rules(), rules_dir=tmp_path)
    assert result["checks"][must_hold] == 1
    assert not result["passed"]


def test_a_missing_column_fails_the_check_that_needs_it(tmp_path):
    result = run_quality_gates(_filings({}).drop(columns="employer_status"), _rules(), rules_dir=tmp_path)
    assert result["checks"]["an active filing names its company"].startswith("failed")
    assert not result["passed"]


def test_a_reviewed_category_of_the_filing_wins_over_the_table(tmp_path):
    rules = dataclasses.replace(
        _rules(), filing_corrections=filing_corrections({"sub_id": "1001", "occupation_category": "OTHER"})
    )
    reviewed = _filings({}).replace({"occupation_category": {"LEGAL": "OTHER"}})
    result = run_quality_gates(reviewed, rules, rules_dir=tmp_path)
    assert result["checks"]["the occupation category is the reviewed one"] == 1


def test_a_rule_naming_a_sub_id_that_is_not_a_filing_stops_with_its_file_and_line(tmp_path):
    rows = "action,match_sub_id,source\nforeign,1001,test\nforeign,9999,test\n"
    (tmp_path / "address_rules.csv").write_text(rows, encoding="utf-8")
    result = run_quality_gates(_filings({}), _rules(), rules_dir=tmp_path)
    assert result["checks"]["every sub_id a rule names is a filing"] == 1
    place = "address_rules.csv line 3: match_sub_id 9999"
    assert result["issues"] == [f"a rule names a sub_id that is not a filing, {place}"]
