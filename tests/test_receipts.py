"""Hard rules of the campaign a gift is for."""

import pytest

from fec import pull
from fec.shared import files, paths, receipts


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
    files.write_rows_atomic(paths.RAW_FILINGS, list(rows[0]), rows)
    found = {
        "committees": {
            "C00000001": {"name": "THE GREAT TASK", "committee_type": "N", "candidate_ids": ["H6WY00159"]},
            "C00000002": {"name": "NRSC", "committee_type": "Y", "candidate_ids": ["S4AK00214"], "party": "REP"},
        },
        "candidates": {"H6WY00159": {"name": "CHENEY, LIZ", "party": "REP", "office": "H", "state": "WY"}},
    }
    monkeypatch.setattr(pull, "_look_up", lambda kind, id_field, ids: {key: found[kind][key] for key in ids})

    pull.add_earmarked_committees()

    listed = files.read_rows(paths.EARMARKED_COMMITTEES)
    assert [(row["committee_name"], row["candidate_name"], row["party"]) for row in listed] == [
        ("LIZ CHENEY FOR WYOMING", "CHENEY, LIZ", "REP"),
        ("NRSC", "", "REP"),
    ]
