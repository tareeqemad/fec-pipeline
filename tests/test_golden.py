"""Clean the golden sample and compare every cell."""

from fec import clean
from fec.cleaning import reports
from fec.shared import files, paths
from tests.fixtures import build_golden


def test_sample_output_is_the_accepted_one():
    actual = build_golden.as_text(build_golden.run_sample())
    expected = build_golden.read_expected()
    assert list(actual.columns) == list(expected.columns)
    assert list(actual["sub_id"]) == list(expected["sub_id"])
    changed = actual.ne(expected)
    report = []
    for column in actual.columns[changed.any()]:
        for row in changed.index[changed[column]][:5]:
            filing = actual.at[row, "sub_id"]
            report.append(f"{column} of {filing}: {expected.at[row, column]!r} is now {actual.at[row, column]!r}")
    assert not report, f"{int(changed.to_numpy().sum())} cells differ:\n" + "\n".join(report)


def test_the_five_reports_are_written_from_the_sample(tmp_path, monkeypatch):
    written = {
        "NEW_OCCUPATIONS_REPORT",
        "EMPLOYER_SPELLINGS_REPORT",
        "IDENTITY_PROPOSALS_REPORT",
        "NAME_FORMS_REPORT",
        "COMMITTEE_REVIEW_REPORT",
    }
    for report in written:
        monkeypatch.setattr(paths, report, tmp_path / f"{report}.csv")
    raw, earlier_keys = build_golden.read_sample()
    reviewed = clean.read_rules()
    output, left_apart = clean.clean_filings(raw, reviewed, earlier_keys)
    reports.write_reports(output, left_apart, raw, reviewed.work_rules.company_names, reviewed.identity.proposed_merges)
    assert {path.stem for path in tmp_path.iterdir()} == written
    assert len(files.read_rows(paths.IDENTITY_PROPOSALS_REPORT)) > 0
    assert len(files.read_rows(paths.NAME_FORMS_REPORT)) > 0
