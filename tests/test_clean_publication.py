"""Exercise clean publication with synthetic outputs and no live services."""

from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from fec import common, paths, publication, rules
from fec.clean import pipeline


@pytest.fixture
def targets(monkeypatch, tmp_path):
    """Create an isolated previous release."""
    for name in (
        "RAW_FILINGS",
        "CLEANED_FILINGS",
        "CLEANED_OFFICES",
        "DONOR_KEYS_CACHE",
        "NEW_OCCUPATIONS_REPORT",
        "EMPLOYER_SPELLINGS_REPORT",
        "IDENTITY_PROPOSALS_REPORT",
        "NAME_FORMS_REPORT",
    ):
        monkeypatch.setattr(paths, name, tmp_path / getattr(paths, name).name)
    monkeypatch.setattr(paths, "REPORTS_DIR", tmp_path / "reports")
    files = pipeline._clean_targets()
    for path in files:
        path.parent.mkdir(exist_ok=True)
        path.write_text("old")
    return files


def publish(files):
    """Stage synthetic replacements."""
    with publication.stage_clean(files) as staged:
        for target, source in staged.items():
            source.write_text("new " + target.name)


@pytest.mark.parametrize("index", range(11))
def test_clean_retry_completes_each_interrupted_replacement(targets, index, monkeypatch):
    replace = Path.replace

    def interrupt(source, destination):
        """Stop publication at the selected replacement."""
        if destination == targets[index]:
            raise OSError("interrupted")
        return replace(source, destination)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", interrupt)
        with pytest.raises(OSError, match="interrupted"):
            publish(targets)
    for reader in (publication.require_complete, rules.read_rules, lambda: publication.recover([])):
        with pytest.raises(ValueError, match=r"Retry clean\.py"):
            reader()
    publication.recover_clean(targets)
    publication.recover_clean(targets)
    publication.require_complete()
    assert all(path.read_text() == "new " + path.name for path in targets)


def test_clean_rejects_edited_destination(targets, monkeypatch):
    def interrupt(source, destination):
        """Stop publication at the selected replacement."""
        raise OSError("interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", interrupt)
        with pytest.raises(OSError, match="interrupted"):
            publish(targets)
    paths.DONOR_KEYS_CACHE.write_text("local edit")
    with pytest.raises(ValueError, match="File changed"):
        publication.recover_clean(targets)
    assert paths.DONOR_KEYS_CACHE.read_text() == "local edit"
    with pytest.raises(ValueError, match=r"Retry clean\.py"):
        publication.require_complete()


def test_report_failure_keeps_prior_generation(targets, monkeypatch):
    output = pd.DataFrame(
        {"sub_id": ["1"], "_matched_key": ["K"], "donor_key": ["K"], "_organization_review": ["hold"]}
    )
    output["_joint_unallocated"] = False
    output["contributor_name"] = "DOE, J"
    output["contribution_receipt_date"] = "2024-01-01"
    output["contribution_receipt_amount"] = 10
    reviewed = SimpleNamespace(
        work_rules=SimpleNamespace(company_names={}), identity=SimpleNamespace(proposed_merges={})
    )
    for func in ("list_namesakes", "list_new_occupations", "list_employer_spellings", "list_name_forms"):
        monkeypatch.setattr(pipeline, func, lambda *args: output)
    monkeypatch.setattr(pipeline.proof, "list_identity_proposals", lambda *args: output)
    monkeypatch.setattr(pipeline.recipients, "review", lambda *args: output)
    monkeypatch.setattr(pipeline.geocode, "read_geocode_cache", dict)
    write = common.write_csv_atomic

    def fail_last(frame, path):
        """Simulate failure while writing the final report."""
        if path.name == paths.NAME_FORMS_REPORT.name:
            raise OSError("report failed")
        write(frame, path)

    monkeypatch.setattr(common, "write_csv_atomic", fail_last)
    with pytest.raises(OSError, match="report failed"), publication.stage_clean(targets) as staged:
        write(output, staged[paths.CLEANED_FILINGS])
        write(output, staged[paths.CLEANED_OFFICES])
        pipeline._save_donor_keys(output, staged[paths.DONOR_KEYS_CACHE])
        pipeline.write_reports(output, [], output, reviewed, staged)
    publication.require_complete()
    assert all(path.read_text() == "old" for path in targets)
