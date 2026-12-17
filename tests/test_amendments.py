"""Exercise amendments, interrupted publication and same-ID corrections."""

from pathlib import Path

import pytest

from fec import changes, common, paths, publication, pull
from tests import rule_rows, test_hard_rules


@pytest.fixture
def page(tmp_path, monkeypatch):
    """Keep all pull inputs and outputs in temporary storage."""
    monkeypatch.setattr(paths, "RECEIPT_TYPES", tmp_path / "types.csv")
    monkeypatch.setattr(paths, "RAW_FILINGS", tmp_path / "raw.csv")
    monkeypatch.setattr(paths, "REPLACED_FILINGS", tmp_path / "history.csv")
    monkeypatch.setattr(paths, "RULES_DIR", tmp_path)
    monkeypatch.setattr(paths, "DONOR_KEYS_CACHE", tmp_path / "keys.csv")
    monkeypatch.setenv("FEC_API_KEY", "test")
    response = {"results": [test_hard_rules._filing("1")], "pagination": {"count": 1}}
    monkeypatch.setattr(pull, "iter_pages", lambda _: iter([response]))
    pull.pull_committee("C00000001", 2026)
    return response


@pytest.mark.parametrize(
    "field,value", [("contribution_receipt_date", "2026-01-01"), ("contributor_name", "DIFFERENT")]
)
def test_existing_id_correction_blocks_publication(page, field, value):
    original = paths.RAW_FILINGS.read_bytes()
    page["results"][0][field] = value
    with pytest.raises(pull.PullError, match=field):
        pull.pull_committee("C00000001", 2026)
    assert paths.RAW_FILINGS.read_bytes() == original


def test_interrupted_publication_replays_before_next_amendment(page, monkeypatch):
    rule = paths.RULES_DIR / "filing_corrections.csv"
    rule.write_text("sub_id,note\n1,reviewed\n", encoding="utf-8")
    paths.DONOR_KEYS_CACHE.write_text("sub_id,donor_key\n1,K\n", encoding="utf-8")
    page["results"][0]["sub_id"] = "2"
    replace = Path.replace

    def interrupt(source, target):
        """Stop just before raw publication."""
        if target == paths.RAW_FILINGS:
            raise OSError("interrupted")
        return replace(source, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", interrupt)
        with pytest.raises(OSError, match="interrupted"):
            pull.pull_committee("C00000001", 2026)
    with pytest.raises(ValueError, match="Retry"):
        publication.require_complete()
    assert pull.read_saved_rows()[0]["sub_id"] == "1"
    page["results"][0]["sub_id"] = "3"
    pull.pull_committee("C00000001", 2026)
    publication.require_complete()
    for path in (rule, paths.DONOR_KEYS_CACHE, paths.RAW_FILINGS):
        assert common.read_rows(path)[0]["sub_id"] == "3"
    history = common.read_rows(paths.REPLACED_FILINGS)
    assert [(row["old_sub_id"], row["new_sub_id"]) for row in history] == [("1", "2"), ("2", "3")]


def test_reissued_transaction_still_needs_review(page):
    for sid in ("2", "3"):
        page["results"][0]["sub_id"] = sid
        pull.pull_committee("C00000001", 2026)
    profile = ("EXAMPLE, TEST", "CITY", "00000", "")
    before = test_hard_rules._cleaned(("1", "A", *profile), ("4", "B", *profile))
    after = test_hard_rules._cleaned(("3", "B", *profile), ("4", "B", *profile))
    empty = rule_rows.identity_rules()
    report = changes.build_report(before, after, empty, empty)
    assert report["kind"].tolist() == [changes.JOINED]
    with pytest.raises(SystemExit):
        changes.stop_on_unreviewed(report)
    reviewed = rule_rows.identity_rules({"action": "merge_keys", "sub_id_a": "3", "sub_id_b": "4"})
    changes.stop_on_unreviewed(changes.build_report(before, after, empty, reviewed))


def test_reissued_transaction_split_is_checked(page):
    page["results"][0]["sub_id"] = "2"
    pull.pull_committee("C00000001", 2026)
    profile = ("EXAMPLE, TEST", "CITY", "00000", "EXAMPLE")
    before = test_hard_rules._cleaned(("1", "A", *profile), ("4", "A", *profile))
    after = test_hard_rules._cleaned(("2", "B", *profile), ("4", "A", *profile))
    empty = rule_rows.identity_rules()
    report = changes.build_report(before, after, empty, empty)
    assert report["kind"].tolist() == [changes.SPLIT]
    with pytest.raises(SystemExit):
        changes.stop_on_unreviewed(report)


def test_recovery_preserves_local_edits(page, monkeypatch):
    page["results"][0]["sub_id"] = "2"
    with monkeypatch.context() as patch:
        patch.setattr(publication, "recover", lambda _: None)
        pull.pull_committee("C00000001", 2026)
    paths.RAW_FILINGS.write_text("local edit", encoding="utf-8")
    with pytest.raises(ValueError, match="File changed"):
        pull.pull_committee("C00000001", 2026)
    assert paths.RAW_FILINGS.read_text(encoding="utf-8") == "local edit"


@pytest.mark.parametrize("field", ["contributor_name", "contributor_employer", "contributor_occupation"])
def test_escaped_apostrophe_is_not_a_correction(page, field):
    saved = pull.read_saved_rows()[0]
    saved[field] = "O''EXAMPLE"
    reported = pull.build_raw_row("1", page["results"][0] | {field: "O'EXAMPLE"})
    pull.check_existing(saved, reported)


def test_receipt_metadata_stays_outside_raw_and_tracks_replacements(page):
    original = paths.RAW_FILINGS.read_bytes()
    item = page["results"][0]
    item.update(filing_form="F3X", line_number="15", line_number_label="Offsets ", memoed_subtotal=False)
    pull.pull_committee("C00000001", 2026)
    assert paths.RAW_FILINGS.read_bytes() == original
    metadata = pull.read_receipt_types()
    assert metadata["1"]["line_number_label"] == "Offsets "
    assert metadata["1"]["memoed_subtotal"] == "False"
    item.update(sub_id="2", line_number="11C", line_number_label="Contributions")
    pull.pull_committee("C00000001", 2026)
    assert list(pull.read_receipt_types()) == ["2"]
    assert pull.read_receipt_types()["2"]["line_number"] == "11C"
