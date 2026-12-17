"""Conservative person matching and independent address corrections."""

from dataclasses import replace

import pandas as pd
import pytest

from fec import rules
from fec.clean import addresses, pipeline
from tests import rule_rows, test_hard_rules
from tests.fixtures import build_golden


@pytest.mark.parametrize(
    "change",
    [
        {"contributor_street_1": "8 OAK ST", "contributor_zip": "02111"},
        {"contributor_street_2": "APT 2"},
        {"_company": "OTHER FIRM", "contributor_occupation": "SURGEON"},
        {"contributor_occupation": "REAL ESTATE DEVELOPER"},
        {"_company": None, "contributor_occupation": None},
    ],
)
def test_a_move_or_job_change_preserves_corroborated_identity(change):
    base = test_hard_rules._row("1", "DOE, JAMIE", "BOSTON", "MA", "02110", "1 MAIN ST")
    rows = [base, base | {"sub_id": "2"} | change]
    for ordered in (rows, rows[::-1]):
        assigned, _ = test_hard_rules._keys(ordered)
        assert assigned["1"] == assigned["2"]


def test_missing_work_does_not_fragment_repeated_filings():
    base = test_hard_rules._row("1", "DOE, JAMIE", "BOSTON", "MA", "02110", "1 MAIN ST", None)
    rows = [base | {"sub_id": str(i), "contributor_occupation": None} for i in range(100)]
    assert len(set(test_hard_rules._keys(rows)[0].values())) == 1


def test_missing_unit_cannot_bridge_conflicting_households():
    base = test_hard_rules._row("1", "DOE, JAMIE", "BOSTON", "MA", "02110", "1 MAIN ST", None)
    rows = [base | {"sub_id": str(i), "contributor_street_2": unit} for i, unit in enumerate(("APT 1", None, "APT 2"))]
    for ordered in (rows, rows[::-1]):
        assigned, _ = test_hard_rules._keys(ordered)
        assert assigned["0"] != assigned["2"]


def test_missing_address_and_job_do_not_prove_identity():
    base = test_hard_rules._row("1", "DOE, JAMIE", "BOSTON", "MA", "02110", None, None)
    assigned, _ = test_hard_rules._keys([base, base | {"sub_id": "2"}])
    assert assigned["1"] != assigned["2"]


def test_display_correction_cannot_join_split_or_move_money():
    raw, _ = build_golden.read_sample()
    raw = pd.concat([raw.iloc[:1]] * 3, ignore_index=True)
    raw["sub_id"] = ["1", "2", "3"]
    raw["contribution_receipt_amount"] = [12.34, -5.67, 0]
    raw["contributor_street_1"] = ["1 MAIN ST", "2 MAIN ST", "1 MAIN ST"]
    raw["contributor_zip"] = ["10024", "10023", "10024"]
    raw["contributor_employer"] = ["ACME LLP", "OTHER FIRM", "ACME LLP"]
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


@pytest.mark.parametrize(
    ("line", "extra", "expected"),
    [
        ("3 PEBBLESTONE", "", ("3 PEBBLESTONE", "")),
        ("3 PEBBLESTONE", "APT 5", ("3 PEBBLESTONE", "APT 5")),
        ("3 PEBBLESTONE #6", "", ("3 PEBBLESTONE", "# 6")),
        ("2 ELM", "", ("2 ELM", "")),
        ("33 E70", "", ("33 E70", "")),
        ("11650NW71PLACE", "", ("11650NW71PLACE", "")),
        ("SUITE 720", "", ("", "STE 720")),
        ("3RD FLOOR", "", ("", "FL 3")),
        ("UNIT 4303", "", ("", "UNIT 4303")),
        ("3 A", "", ("", "# 3A")),
        ("C00135541", "", ("", "# C00135541")),
    ],
)
def test_numbered_streets_keep_actual_units(line, extra, expected):
    assert addresses.standardize_street(line, extra, "IRVINE", "CA", "92604") == expected


def test_inferred_street_alone_does_not_join_people():
    sample, _ = build_golden.read_sample()
    raw = pd.concat([sample.iloc[:1]] * 2, ignore_index=True)
    raw["sub_id"] = ["1", "2"]
    raw["contributor_street_1"] = "3 PEBBLESTONE"
    raw["contributor_street_2"] = None
    raw["contributor_employer"] = None
    raw["contributor_occupation"] = None
    raw["contribution_receipt_amount"] = [750.25, 500.75]
    reviewed = rules.read_rules()
    clean, _ = pipeline.clean(raw, reviewed, {})
    assert clean["contributor_street_1"].tolist() == ["3 PEBBLESTONE"] * 2
    assert clean["contributor_street_2"].isna().all()
    assert clean["donor_key"].nunique() == 2
    approved = replace(reviewed.identity, merges=(("1", "2"),))
    merged, _ = pipeline.clean(raw, replace(reviewed, identity=approved), {})
    assert merged.at[0, "donor_key"] == merged.at[1, "donor_key"]
    assert merged["contribution_receipt_amount"].tolist() == [750.25, 500.75]


def _nickname_case():
    """Return a reviewed pair with unequal ZIP precision."""
    left = test_hard_rules._row("1", "DOE, RONALD", "BOSTON", "MA", "02110", "1 MAIN ST")
    right = test_hard_rules._row("2", "DOE, RON", "BOSTON", "MA", "02110-1234", "1 MAIN ST")
    review = {
        "action": "confirm_alias",
        "sub_id_a": "1",
        "sub_id_b": "2",
        "name_a": "DOE, RONALD",
        "name_b": "DOE, RON",
        "evidence": "Repeated recipient matches",
    }
    return left, right, review


def test_nickname_needs_review_and_allows_missing_zip_extension():
    left, right, review = _nickname_case()
    other = right | {"sub_id": "3", "contributor_street_1": "9 OAK ST", "_company": None}
    for rows in ([left, right, other], [other, right, left]):
        before, _ = test_hard_rules._keys(rows)
        assert before["1"] != before["2"]
        after, _ = test_hard_rules._keys(rows, review)
        assert after["1"] == after["2"] != after["3"]


@pytest.mark.parametrize(
    "change",
    [
        {"contributor_name": "DOE, DON"},
        {"_generational_suffix": "JR"},
        {"contributor_street_2": "APT 7"},
        {"contributor_street_1": "4 MAIN ST"},
        {"contributor_zip": "02111"},
    ],
)
def test_review_cannot_override_changed_alias_evidence(change):
    left, right, review = _nickname_case()
    with pytest.raises(ValueError, match="Conflicting alias evidence"):
        test_hard_rules._keys([left, right | change], review)


def test_review_cannot_bridge_conflicting_middle_names():
    left, right, review = _nickname_case()
    left["contributor_name"] = review["name_a"] = "DOE, RONALD J"
    right["contributor_name"] = review["name_b"] = "DOE, RON A"
    with pytest.raises(ValueError, match="Conflicting alias evidence"):
        test_hard_rules._keys([left, right], review)
