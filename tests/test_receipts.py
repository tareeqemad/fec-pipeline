"""Hard rules of which receipts are gifts, and to whom."""

import pandas as pd
import pytest

from fec import clean, pull
from fec.shared import common, paths, receipts


# Return one raw filing on this line of the form.
def _receipt(line, memo_code="", memo_text="", text="", committee="C00797670"):
    return {
        "sub_id": f"{line}{memo_code}{memo_text}",
        "committee_id": committee,
        "contribution_receipt_amount": 10.0,
        "fec_line_number": line,
        "fec_memo_code": memo_code,
        "fec_memo_text": memo_text,
        "fec_receipt_text": text,
    }


@pytest.mark.parametrize(
    ("receipt", "kind"),
    [
        (_receipt("11AI"), receipts.CONTRIBUTION),
        (_receipt("11C", memo_code="X"), receipts.MEMO),
        (_receipt("15", text="OFFSET TO PROCESSING FEE"), receipts.OFFSET),
        (_receipt("16"), receipts.REFUND),
        (_receipt("17", text="INTEREST"), receipts.OTHER_INCOME),
        (_receipt("17", memo_text="NON-CONTRIBUTION ACCOUNT"), receipts.CONTRIBUTION),
        (_receipt("17", memo_text="NON-CONTRIBUTION ACCOUNT - SEE REFUND, LINE 28A"), receipts.CONTRIBUTION),
        (_receipt("17", memo_text="NON-CONTRIBUTION ACCOUNT: REFUND OF OVERPAYMENT"), receipts.OTHER_INCOME),
        (_receipt("17", memo_code="X", memo_text="* NON-CONTRIBUTION ACCOUNT"), receipts.MEMO),
    ],
)
def test_each_receipt_is_named_by_its_line_and_memo(receipt, kind):
    assert receipts.name_kinds(pd.DataFrame([receipt])).tolist() == [kind]


def test_a_line_nobody_read_stops_the_run():
    with pytest.raises(ValueError, match=r"does not know \(12\), the first 12"):
        receipts.name_kinds(pd.DataFrame([_receipt("11AI"), _receipt("12")]))


def test_only_contributions_are_cleaned():
    raw = pd.DataFrame([_receipt("15"), _receipt("11AI"), _receipt("11AI", memo_code="X")])
    assert clean.select_contributions(raw)["sub_id"].tolist() == ["11AI"]


@pytest.mark.parametrize(
    ("text", "earmark"),
    [
        ("EARMARKED FOR BELL FOR MISSOURI (C00842336)", ("C00842336", "BELL FOR MISSOURI")),
        ("EARMARK FOR IOWANS FOR ZACH NUNN (C00784389)", ("C00784389", "IOWANS FOR ZACH NUNN")),
        ("EARMARKED FOR EARMARKED FOR NAME (C00000001)", ("C00000001", "NAME")),
        ("EARMARKED FOR (C00859041)", ("C00859041", "")),
        ("EARMARKED FOR MULLIN FOR AMERICA ()", ("", "")),
        ("", ("", "")),
    ],
)
def test_the_earmark_is_read_from_the_filed_text(text, earmark):
    assert receipts.read_earmark(text) == earmark


def test_a_new_campaign_is_listed_under_the_name_of_its_newest_gift(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "RAW_FILINGS", tmp_path / "raw.csv")
    monkeypatch.setattr(paths, "EARMARKED_COMMITTEES", tmp_path / "earmarked.csv")
    dated = [
        ("2022-01-01", "EARMARKED FOR CHENEYFORWYOMING (C00000001)"),
        ("2022-02-01", "EARMARKED FOR LIZ CHENEY FOR WYOMING (C00000001)"),
        ("2022-03-01", "EARMARKED FOR (C00000001)"),
        ("2022-03-01", "EARMARKED FOR NRSC (C00000002)"),
    ]
    rows = [{"contribution_receipt_date": date, "fec_receipt_text": text} for date, text in dated]
    common.write_rows_atomic(paths.RAW_FILINGS, list(rows[0]), rows)
    found = {
        "committees": {
            "C00000001": {"name": "THE GREAT TASK", "committee_type": "N", "candidate_ids": ["H6WY00159"]},
            "C00000002": {"name": "NRSC", "committee_type": "Y", "candidate_ids": ["S4AK00214"], "party": "REP"},
        },
        "candidates": {"H6WY00159": {"name": "CHENEY, LIZ", "party": "REP", "office": "H", "state": "WY"}},
    }
    monkeypatch.setattr(pull, "_look_up", lambda kind, id_field, ids: {key: found[kind][key] for key in ids})

    pull.add_earmarked_committees()

    listed = common.read_rows(paths.EARMARKED_COMMITTEES)
    assert [(row["committee_name"], row["candidate_name"], row["party"]) for row in listed] == [
        ("LIZ CHENEY FOR WYOMING", "CHENEY, LIZ", "REP"),
        ("NRSC", "", "REP"),
    ]
