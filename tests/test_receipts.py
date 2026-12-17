"""Check Schedule A classification and receipt alignment."""

import pandas as pd
import pytest

from fec import paths, receipts


def _record(sid, line, **fields):
    """Build a complete metadata row."""
    return dict.fromkeys(receipts.FIELDS, "") | {"sub_id": sid, "filing_form": "F3X", "line_number": line} | fields


def test_form_and_memo_take_precedence_over_line_and_description():
    rows = [
        _record("1", "11AI", receipt_type="24T"),
        _record("2", "11C", memo_code="X"),
        _record("3", "11C", memoed_subtotal="True"),
        _record("4", "11C", memoed_subtotal="False"),
        _record("5", "15", receipt_type_desc="CONTRIBUTION"),
        _record("6", "16"),
        _record("7", "17"),
        _record("8", "11AI", filing_form="F3"),
        _record("9", "99"),
        _record("10", "11AI", memo_code="?"),
    ]
    assert receipts.classify(pd.DataFrame(rows)).tolist() == [
        "contribution",
        "memo",
        "memo",
        "contribution",
        "expense_offset",
        "refund",
        "other_receipt",
        "unclassified",
        "unclassified",
        "unclassified",
    ]


def test_metadata_joins_by_id_and_rejects_incomplete_snapshots(tmp_path, monkeypatch):
    path = tmp_path / "types.csv"
    monkeypatch.setattr(paths, "RECEIPT_TYPES", path)
    pd.DataFrame([_record("02", "17"), _record("01", "11AI")]).to_csv(path, index=False)
    filings = pd.DataFrame({"sub_id": ["01", "02"]}, index=[13, 19])
    assert receipts.for_filings(filings)["receipt_category"].to_dict() == {13: "contribution", 19: "other_receipt"}
    with pytest.raises(ValueError, match="sub_ids"):
        receipts.for_filings(filings.iloc[:1])
    with pytest.raises(ValueError, match="sub_ids"):
        receipts.for_filings(filings.assign(sub_id="01"))
    pd.DataFrame([_record("01", "15")] * 2).to_csv(path, index=False)
    with pytest.raises(ValueError, match="duplicate"):
        receipts.for_filings(filings)
