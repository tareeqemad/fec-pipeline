"""Clean the golden sample and compare every cell."""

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
