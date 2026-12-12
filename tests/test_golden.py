"""Clean and resolve a fixed sample of whole donors and compare every cell with the accepted output.

When a change is meant to alter the output, read the differences this test prints, then accept them with
python tests/fixtures/build_golden.py --expected
"""

import io

import pandas as pd

from tests.fixtures.build_golden import EXPECTED, run_sample


def _as_text(df: pd.DataFrame) -> pd.DataFrame:
    # Through CSV text, as the pipeline writes it, so a date or a number compares as the file shows it.
    buffer = io.StringIO()
    df.to_csv(buffer, index=False)
    buffer.seek(0)
    return pd.read_csv(buffer, dtype=str, keep_default_na=False)


def test_sample_output_is_the_accepted_one():
    actual = _as_text(run_sample())
    expected = pd.read_csv(EXPECTED, dtype=str, keep_default_na=False)
    assert list(actual.columns) == list(expected.columns)
    assert list(actual["sub_id"]) == list(expected["sub_id"])
    changed = actual.ne(expected)
    report = []
    for column in actual.columns[changed.any()]:
        for row in changed.index[changed[column]][:5]:
            filing = actual.at[row, "sub_id"]
            report.append(f"{column} of {filing}: {expected.at[row, column]!r} is now {actual.at[row, column]!r}")
    assert not report, f"{int(changed.to_numpy().sum())} cells differ:\n" + "\n".join(report)
