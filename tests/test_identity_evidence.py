"""Conservative person matching and independent address corrections."""

from dataclasses import replace

import pandas as pd
import pytest

from fec import rules
from fec.clean import addresses, pipeline
from tests import rule_rows, test_hard_rules
from tests.fixtures import build_golden


@pytest.mark.parametrize(
    "different",
    [
        {"contributor_street_1": "8 OAK ST"},
        {"contributor_street_2": "APT 2"},
        {"_company": "OTHER FIRM"},
        {"contributor_occupation": "SURGEON"},
        {"contributor_zip": "02111"},
        {"_generational_suffix": "JR"},
    ],
)
def test_same_name_cannot_override_conflicting_evidence(different):
    base = test_hard_rules._row("1", "DOE, JAMIE", "BOSTON", "MA", "02110", "1 MAIN ST")
    rows = [base, base | {"sub_id": "2"} | different, base | {"sub_id": "3", "_company": None}]
    for ordered in (rows, rows[::-1]):
        assigned, _ = test_hard_rules._keys(ordered)
        assert len(set(assigned.values())) == 3


def test_no_job_or_no_address_cannot_supply_proof():
    base = test_hard_rules._row("1", "DOE, JAMIE", "BOSTON", "MA", "02110", "1 MAIN ST")
    for missing in ({"_company": None, "contributor_occupation": None}, {"contributor_street_1": None}):
        rows = [base | missing, base | missing | {"sub_id": "2"}]
        assigned, _ = test_hard_rules._keys(rows)
        assert assigned["1"] != assigned["2"]


def test_display_correction_cannot_join_split_or_move_money():
    raw, _ = build_golden.read_sample()
    raw = pd.concat([raw.iloc[:1]] * 3, ignore_index=True)
    raw["sub_id"] = ["1", "2", "3"]
    raw["contribution_receipt_amount"] = [12.34, -5.67, 0]
    raw["contributor_street_1"] = ["1 MAIN ST", "2 MAIN ST", "1 MAIN ST"]
    raw["contributor_zip"] = ["10024", "10023", "10024"]
    raw["contributor_employer"] = "ACME LLP"
    raw["contributor_occupation"] = "ATTORNEY"
    reviewed = rules.read_rules()
    base = replace(reviewed, address_rules=reviewed.address_rules.iloc[:0], foreign_filings=frozenset())
    fixes = addresses.build_address_fixes(
        rule_rows.rule_rows(
            "address_rules.csv",
            {
                "action": "fix",
                "match_street": "2 MAIN ST",
                "match_state": "NY",
                "match_zip": "10023",
                "match_sub_id": "2",
                "street": "1 MAIN ST",
                "zip": "10024",
                "source": "test",
            },
        )
    )
    before, _ = pipeline.clean(raw, base, {})
    after, _ = pipeline.clean(raw, replace(base, address_rules=fixes, foreign_filings=frozenset({"3"})), {})
    assert after.loc[1, "contributor_zip"] == "10024"
    assert after.loc[2, "contributor_state"] == "ZZ"
    assert before.donor_key[0] == before.donor_key[2] != before.donor_key[1]
    for col in ("sub_id", "donor_key", "identity_status", "contribution_receipt_amount"):
        pd.testing.assert_series_equal(before[col], after[col])
    pd.testing.assert_series_equal(raw.contribution_receipt_amount, after.contribution_receipt_amount)
