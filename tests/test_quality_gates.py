"""Each quality gate fails only on the filing breaking it."""

import pandas as pd
import pytest

from fec import rules
from fec.clean import pipeline
from tests import rule_rows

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

BREAKING = {
    "sub_id is a unique number": {"sub_id": "10O2"},
    "transaction_id is unique": {"transaction_id": "T1001"},
    "every contribution has a readable amount": {"contribution_receipt_amount": "ONE HUNDRED"},
    "every contribution has a readable date": {"contribution_receipt_date": "JANUARY"},
    "no contribution is dated more than 60 days ahead": {"contribution_receipt_date": "2099-01-05"},
    "every two-year period is a number": {"two_year_transaction_period": "TWENTY"},
    "the recipient is a committee of data/reference/committees.csv": {"recipient_committee": "NO SUCH PAC"},
    "no name holds ` ; [ ] or @": {"contributor_first_name": "JA[NE"},
    "an employer or previous employer is not a work status or no answer": {"contributor_employer": "N/A"},
    "every filing has an entity type, the FEC's code or a reviewed row's": {"entity_type": None},
}


def _filings(*changes: dict) -> pd.DataFrame:
    """Return filings that break no check."""
    rows = [GOOD_FILING] + [
        GOOD_FILING | {"sub_id": f"{2001 + number}", "transaction_id": f"T{2001 + number}"} | change
        for number, change in enumerate(changes)
    ]
    return pd.DataFrame(rows)


def test_a_filing_that_breaks_nothing_passes_every_check():
    result = pipeline.run_quality_gates(_filings({}), ())
    assert result["issues"] == []
    assert set(result["checks"]) == set(BREAKING) | {"every sub_id a rule names is a filing"}


@pytest.mark.parametrize("must_hold", list(BREAKING))
def test_each_check_fails_on_the_filing_that_breaks_it(must_hold):
    result = pipeline.run_quality_gates(_filings(BREAKING[must_hold]), ())
    assert result["checks"][must_hold] == 1
    assert not result["passed"] and result["issues"][0].endswith(BREAKING[must_hold].get("sub_id", "2001"))


def test_a_missing_column_fails_the_check_that_needs_it():
    result = pipeline.run_quality_gates(_filings({}).drop(columns="contributor_employer"), ())
    assert result["checks"]["an employer or previous employer is not a work status or no answer"].startswith("failed")
    assert not result["passed"]


def test_a_repeated_sub_id_breaks_the_unique_number_check():
    result = pipeline.run_quality_gates(_filings({"sub_id": "1001"}), ())
    assert result["checks"]["sub_id is a unique number"] == 1


def test_a_rule_naming_a_sub_id_that_is_not_a_filing_stops_with_its_file_and_line():
    rows = rule_rows.rule_rows(
        "address_rules.csv",
        *({"action": "foreign", "match_sub_id": sub_id, "source": "test"} for sub_id in ("1001", "9999")),
    )
    result = pipeline.run_quality_gates(_filings({}), rules.find_named_filings(rows))
    assert result["checks"]["every sub_id a rule names is a filing"] == 1
    place = "address_rules.csv line 3: match_sub_id 9999"
    assert result["issues"] == [f"a rule names a sub_id that is not a filing, {place}"]
