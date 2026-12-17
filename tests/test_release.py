"""Verify snapshot review decisions fail closed."""

from collections import Counter

import pytest

from fec import paths, release


def test_evidence_is_order_independent_and_sensitive_to_changes():
    row = {"sub_id": "0001", "amount": "15"}
    assert release.fingerprint(row) == release.fingerprint(dict(reversed(row.items())))
    assert release.fingerprint(row) != release.fingerprint(row | {"amount": "16"})


@pytest.mark.parametrize("updated", [["b"], ["a", "a"], []])
def test_missing_new_or_duplicate_evidence_requires_review(updated):
    with pytest.raises(ValueError, match="Recheck evidence"):
        release.require_same("test", Counter(["a"]), Counter(updated))


def test_separate_pair_is_symmetric_and_excludes_self():
    row = {"donor_key_a": "b", "donor_key_b": "a"}
    assert release.pair(row) == ("a", "b")
    with pytest.raises(ValueError, match="distinct"):
        release.pair(row | {"donor_key_a": "a"})


def test_splits_require_the_reviewed_members_and_amount(monkeypatch, tmp_path):
    monkeypatch.setattr(release, "REVIEW", tmp_path / "release")
    monkeypatch.setattr(paths, "CHANGES_REPORT", tmp_path / "changes.csv")
    (tmp_path / "review_283.csv").write_text(
        "main_key,after_keys,reason_ar,receipts,signed_usd\nk,a b,evidence,2,15.00\n"
    )
    header = "donor_key,after,filings,money,reviewed\n"
    paths.CHANGES_REPORT.write_text(header + "k,b + a,2,15,no shared proof\n")
    assert release.check_splits() == 1
    for row in ("k,a + c,2,15", "k,a + b,2,15.01", "k,a + b,3,15"):
        paths.CHANGES_REPORT.write_text(header + row + ",no shared proof\n")
        with pytest.raises(ValueError, match="Recheck split"):
            release.check_splits()
