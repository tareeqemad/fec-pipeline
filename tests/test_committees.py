"""Test receipt roles, history, evidence and holds."""

from unittest.mock import Mock

import pandas as pd
import pytest

from fec import loader, pull
from fec.matching import committees, keys
from fec.shared import files, gates, paths
from tests import filings

_PAYER = "C00000001"
_OTHER = "C00000002"
_TARGET = "C00000003"


# Give two committees one spelling and different IDs.
def _registry(decisions=None):
    entry = {
        "first_filing": "2023-01-01",
        "last_filing": "2024-12-31",
        "known_names": "EXAMPLE PAC|OLD PAC",
        "payer_name": "EXAMPLE PAC",
    }
    return committees.CommitteeRules(
        {
            (_PAYER, "2024"): entry,
            (_OTHER, "2024"): entry,
            (_TARGET, "2024"): entry | {"known_names": "THE CAMPAIGN", "payer_name": "THE CAMPAIGN"},
        },
        decisions or {},
    )


# Build one committee receipt with an independent target.
def _row(**updates):
    raw = filings.row("1", "EXAMPLE PAC, ", "CITY", "NY", "10001", "17 OAK ST")
    return (
        raw
        | {
            "entity_type": "COMMITTEE/PAC",
            "contributor_name": "EXAMPLE PAC",
            "committee_id": "C00797670",
            "fec_contributor_id": _PAYER,
            "fec_line_number": "11C",
            "fec_receipt_text": f"EARMARKED FOR THE CAMPAIGN ({_TARGET})",
        }
        | updates
    )


def test_same_name_different_ids_and_same_id_different_names():
    df = pd.DataFrame(
        [_row(), _row(sub_id="2", fec_contributor_id=_OTHER), _row(sub_id="3", contributor_name="OLD PAC")]
    )
    committees.resolve_committees(df, _registry())
    assert keys.build_committee_keys(df).tolist() == [_PAYER, _OTHER, _PAYER]
    assert set(df.contributor_last_name) == {"EXAMPLE PAC"}
    assert set(df.earmarked_committee_id) == {_TARGET}


@pytest.mark.parametrize("number", ["", _TARGET, "C00000004"])
def test_missing_conflicting_or_unknown_payer_is_never_identified_by_name(number):
    df = pd.DataFrame([_row(sub_id=i, fec_contributor_id=number) for i in ("4", "5")])
    committees.resolve_committees(df, _registry())
    df["donor_key"] = keys.build_committee_keys(df)
    assert df.donor_key.tolist() == ["held-4", "held-5"]
    assert keys.find_held_filings(df, set()).all()
    assert set(df.earmarked_committee_id) == {_TARGET}


@pytest.mark.parametrize(
    "text",
    [
        "EARMARKED FOR SOMEONE ELSE (C00000003)",
        "EARMARKED FOR THE CAMPAIGN ()",
        "EARKED CONTRIBUTION FOR SOMEONE",
        "EARMARKED FOR THE CAMPAIGN (C00000003) (C00000004)",
        "EARMARKED FOR THE CAMPAIGN (C00000004)",
    ],
)
def test_incomplete_or_conflicting_destination_preserves_payer(text):
    df = pd.DataFrame([_row(fec_receipt_text=text)])
    committees.resolve_committees(df, _registry())
    assert df.at[0, "resolution_status"] == "held"
    assert df.at[0, "earmarked_committee_id"] == ""
    assert df.at[0, "contributor_committee_id"] == _PAYER


def test_no_match_outside_cycles_and_filing_dates():
    df = pd.DataFrame([_row(two_year_transaction_period=2026), _row(contribution_receipt_date="2022-10-04")])
    committees.resolve_committees(df, _registry())
    assert set(df.resolution_status) == {"held"}
    assert set(df.contributor_committee_id) == {""}


def test_review_moves_one_earmark_and_preserves_original_and_individual():
    evidence = {
        "transaction_id": "T1",
        "recipient_id": "C00797670",
        "contributor_id": _PAYER,
        "reported_id": _TARGET,
        "committee_id": _OTHER,
        "date": "2024-03-05",
        "amount": "100.00",
        "evidence_id": "987",
    }
    registry = _registry({("1", "destination"): evidence})
    row = _row(entity_type="INDIVIDUAL", donor_key="person")
    df = pd.DataFrame([row, row | {"sub_id": "2"}])
    committees.resolve_committees(df, registry)
    assert df.donor_key.tolist() == ["person", "person"]
    assert df.contribution_receipt_amount.tolist() == [100, 100]
    assert df.reported_committee_id.tolist() == [_TARGET, _TARGET]
    assert df.earmarked_committee_id.tolist() == [_OTHER, ""]
    assert df.resolution_status.tolist() == ["verified", "held"]
    assert df.destination_evidence_id.tolist() == ["987", ""]
    with pytest.raises(ValueError, match="Stale"):
        committees.resolve_committees(df.assign(contribution_receipt_amount=100.01), registry)


def test_a_counterpart_filing_cannot_confirm_multiple_decisions():
    row = {"action": "payer", "sub_id": "1", "evidence_id": "123"}
    with pytest.raises(ValueError, match="twice"):
        committees.read_committees([row, row | {"sub_id": "2"}])


def test_gates_reject_unproven_target_and_name_based_payer_key():
    df = pd.DataFrame(
        [_row(donor_key="name", previous_employer="", resolution_status="verified", earmarked_committee_id=_TARGET)]
    )
    issues = gates.run_quality_gates(df)
    assert any("committee keys" in issue for issue in issues)
    assert any("destination status" in issue for issue in issues)


def test_ambiguous_candidate_and_party_committees_keep_candidate_empty():
    entry = {
        "committee_id": _TARGET,
        "cycle": 2024,
        "committee_type": "H",
        "name": "PAC",
        "candidate_ids": ["H1", "H2"],
        "first_file_date": "2023-01-01",
        "last_file_date": "2024-12-31",
    }
    candidates = {"H1": {"cycles": [2024]}, "H2": {"cycles": [2024]}}
    assert not pull.build_history_row(entry, [entry], candidates, "")["candidate_id"]
    assert not pull.build_history_row(entry, [entry], {"H1": candidates["H1"]}, "")["candidate_id"]
    candidates["H2"] = {"cycles": [2022]}
    assert pull.build_history_row(entry, [entry], candidates, "")["candidate_id"] == "H1"
    assert not pull.build_history_row(entry | {"committee_type": "Y"}, [entry], candidates, "")["candidate_id"]


def test_registry_update_never_fetches_receipts_or_overwrites_another_cycle(tmp_path, monkeypatch):
    history = tmp_path / "registry.csv"
    monkeypatch.setattr(paths, "COMMITTEE_HISTORY", history)
    entry = {
        "committee_id": _PAYER,
        "cycle": 2024,
        "committee_type": "N",
        "name": "NEW PAC",
        "candidate_ids": [],
        "first_file_date": "2020-01-01",
        "last_file_date": "2025-01-01",
    }
    previous = entry | {"name": "OLD PAC", "cycle": 2022}
    old = pull.build_history_row(previous, [previous], {}, "OLD PAC")
    files.write_rows_atomic(history, list(old), [old])
    fetch = Mock(return_value={"results": [entry, previous]})
    monkeypatch.setattr(pull, "fetch_page", fetch)
    pull.refresh_committee_history(_PAYER, 2024)
    fetch.assert_called_once()
    assert fetch.call_args.args[0].endswith(f"/committee/{_PAYER}/history/")
    rows = files.read_rows(history)
    assert rows[0] == old
    assert rows[1]["payer_name"] == "OLD PAC"
    assert rows[1]["known_names"] == "NEW PAC|OLD PAC"


def test_mismatched_committee_profiles_abort_the_load():
    cursor = Mock()
    cursor.fetchone.side_effect = [(2, 2, 2), None, (_PAYER,)]
    with pytest.raises(RuntimeError, match="Committee contributions"):
        loader.check_views(cursor)
