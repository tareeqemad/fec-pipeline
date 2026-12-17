"""Regression checks for committee identities and transaction amounts."""

from decimal import Decimal

import pandas as pd
import pytest

from fec import common, paths, pull
from fec.database import load
from fec.match import keys, proof
from tests import rule_rows, test_hard_rules


def test_candidate_committee_ids_survive_renames_and_name_collisions():
    filings = pd.DataFrame(
        {
            "contributor_name": ["SAME", "SAME", "RENAMED", "SAME", "SAME"],
            "fec_entity_type": ["CCM", "CCM", "CCM", "PAC", "PAC"],
            "fec_contributor_id": ["C00502575", "C00718387", "C00718387", "C00718387", None],
        }
    )
    dem, rep, renamed, pac, missing = keys.build_organization_keys(filings)
    assert dem == "9bc76ad46b4f"
    assert rep == renamed
    assert pac == missing
    assert len({dem, rep, pac}) == 3


def test_swapped_amounts_pass_totals_but_stop_the_load():
    df = pd.DataFrame(
        {
            "sub_id": ["1", "2"],
            "transaction_id": ["A", "B"],
            "committee_id": [1, 1],
            "recipient_committee": ["AIPAC"] * 2,
            "two_year_transaction_period": [2024] * 2,
            "contribution_receipt_amount": [100.21, 200.32],
            "donor_key": ["x", "y"],
            "contribution_receipt_date": ["2024-01-02", "2024-01-03"],
        }
    )
    load.check_loaded_totals(test_hard_rules.TotalsCursor([(1, 2024, 2, Decimal("300.53"))]), df)
    rows = [
        (1, "A", "AIPAC", 2024, Decimal("100.21"), "x", "2024-01-02"),
        (2, "B", "AIPAC", 2024, Decimal("200.32"), "y", "2024-01-03"),
    ]
    load.check_loaded_filings(test_hard_rules.TotalsCursor(rows), df)
    with pytest.raises(RuntimeError, match="sub_id 1"):
        load.check_loaded_filings(
            test_hard_rules.TotalsCursor(rows), df.assign(contribution_receipt_date=["2024-01-03", "2024-01-02"])
        )
    with pytest.raises(RuntimeError, match="sub_id 1"):
        load.check_loaded_filings(
            test_hard_rules.TotalsCursor(rows), df.iloc[::-1].assign(contribution_receipt_amount=[100.21, 200.32])
        )


def test_incomplete_or_changed_pull_preserves_raw_file(tmp_path, monkeypatch):
    raw = tmp_path / "raw.csv"
    monkeypatch.setattr(paths, "RAW_FILINGS", raw)
    monkeypatch.setattr(paths, "RECEIPT_TYPES", tmp_path / "types.csv")
    monkeypatch.setenv("FEC_API_KEY", "test")
    page = {"results": [test_hard_rules._filing("1")], "pagination": {"count": 1}}
    monkeypatch.setattr(pull, "iter_pages", lambda _: iter([page]))
    pull.pull_committee("C00000001", 2026)
    original = raw.read_bytes()
    page["results"].append(test_hard_rules._filing("2"))
    page["pagination"]["count"] = 3
    with pytest.raises(pull.PullError, match="Incomplete"):
        pull.pull_committee("C00000001", 2026)
    assert raw.read_bytes() == original
    page["pagination"]["count"] = 2
    page["results"][0]["contribution_receipt_amount"] = 10.01
    with pytest.raises(pull.PullError, match="amount"):
        pull.pull_committee("C00000001", 2026)
    assert raw.read_bytes() == original


def test_same_street_in_different_states_is_not_enough():
    rows = test_hard_rules._two_cities(street_b="1 ELM ST")
    rows[1]["contributor_state"] = "NY"
    donors, _ = test_hard_rules._keys(rows)
    assert len(set(donors.values())) == 2


def test_missing_initial_cannot_bridge_conflicting_middle_names():
    rows = [
        test_hard_rules._row(str(i), name, "ENCINO", "CA", "91316", "1 ELM ST")
        for i, name in enumerate(("DOE, CASEY I", "DOE, CASEY", "DOE, CASEY L"))
    ]
    for order in [rows, rows[::-1]]:
        donors, _ = test_hard_rules._keys(order)
        assert donors["0"] != donors["2"]


def test_raw_snapshot_catches_changed_amounts_and_missing_rows():
    raw = pd.DataFrame(
        {
            "sub_id": ["1", "2"],
            "committee_id": ["C00797670"] * 2,
            "transaction_id": ["a", "b"],
            "two_year_transaction_period": ["2026"] * 2,
            "contribution_receipt_date": ["2026-03-01"] * 2,
            "contribution_receipt_amount": ["-1.03", "2.10"],
        }
    )
    cleaned = raw.assign(recipient_committee="AIPAC", contribution_receipt_amount=[-1.03, 2.1])
    load.check_raw_filings(raw, cleaned.iloc[::-1])
    with pytest.raises(ValueError, match="sub_id 1"):
        load.check_raw_filings(raw, cleaned.assign(contribution_receipt_amount=[2.1, -1.03]))
    with pytest.raises(ValueError, match="sub_ids"):
        load.check_raw_filings(raw, cleaned.iloc[:1])
    with pytest.raises(ValueError, match="Invalid amount"):
        common.exact_amount("2.101")


@pytest.mark.parametrize("amount", ["NaN", "Infinity", "1.009", "10000000000000.00"])
def test_unrepresentable_amounts_are_rejected(amount):
    with pytest.raises(pull.PullError):
        pull.read_amount("99", amount)
    with pytest.raises(ValueError):
        common.exact_amount(amount)


def test_scan_rejects_duplicate_and_estimated_results():
    row = test_hard_rules._filing("1")
    with pytest.raises(pull.PullError, match="duplicate"):
        pull.scan_period(iter([{"results": [row, row], "pagination": {"count": 2}}]), "C00000001", 2026)
    with pytest.raises(pull.PullError, match="approximate"):
        pull.scan_period(
            iter([{"results": [row], "pagination": {"count": 1, "is_count_exact": False}}]), "C00000001", 2026
        )


@pytest.mark.parametrize("suffix", ["JR", "JR.", "SR.", "III"])
def test_generation_between_commas_stays_out_of_given_name(suffix):
    filed = proof.read_filed_name(f"SMITH, {suffix}, SAM")
    assert filed.suffix == suffix.rstrip(".")
    assert filed.first == "SAM"
    assert filed.middle == ""
    assert not proof.read_filed_name("SMITH, JR").first


def test_cleaned_file_cannot_bypass_a_filing_separation():
    rules = rule_rows.identity_rules(
        {"action": "separate_filings", "sub_id_a": "1", "sub_id_b": "2", "evidence": "uncertain"}
    )
    df = pd.DataFrame({"sub_id": ["1", "2"], "donor_key": ["one", "one"]})
    with pytest.raises(ValueError, match="Separated filings"):
        keys.check_separated_filings(df, rules)
