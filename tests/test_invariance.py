"""What the cleaning must not depend on, on the sample."""

import pandas as pd
import pytest

from fec import common, rules
from fec.clean import pipeline, work
from fec.match import keys
from tests.fixtures import build_golden

STRANGERS = 300


def _changed_rows(expected: pd.DataFrame, actual: pd.DataFrame) -> list[str]:
    """Return the rows that differ between two outputs."""
    changed = expected.ne(actual)
    rows = changed.index[changed.any(axis=1)]
    names = common.show_names(expected)
    return [f"{names[row]} {expected.at[row, 'sub_id']}" for row in rows]


def _donors(output: pd.DataFrame) -> set[frozenset]:
    """Return each donor's set of filings."""
    return {frozenset(sub_ids) for _, sub_ids in output.groupby("donor_key")["sub_id"]}


def test_the_order_of_the_rows_changes_nothing():
    raw, earlier_keys = build_golden.read_sample()
    reversed_raw = raw.iloc[::-1].reset_index(drop=True)
    assert (
        _changed_rows(
            build_golden.read_expected(), build_golden.as_text(build_golden.clean_sample(reversed_raw, earlier_keys))
        )
        == []
    )


def test_without_the_key_cache_the_donors_and_their_names_are_the_same():
    raw, _ = build_golden.read_sample()
    expected = build_golden.read_expected()
    actual = build_golden.as_text(build_golden.clean_sample(raw, {}))
    assert _donors(actual) == _donors(expected)
    renamed = common.show_names(expected).ne(common.show_names(actual))
    assert list(expected.loc[renamed, "sub_id"]) == []


def _strangers(raw: pd.DataFrame, expected: pd.DataFrame) -> pd.DataFrame:
    """Return filings of strangers sharing a surname and city."""
    people = expected[
        expected["entity_type"].eq("INDIVIDUAL")
        & ~expected["donor_key"].isin(keys.find_held_keys(rules.read_rules().identity))
        & expected["contributor_city"].ne("")
    ]
    copied = people.drop_duplicates("contributor_last_name").head(STRANGERS)["sub_id"]
    strangers = raw.set_index("sub_id").loc[copied].reset_index()
    numbers = pd.Series(range(len(strangers)))
    strangers["sub_id"] = "9" + numbers.astype(str).str.zfill(18)
    strangers["transaction_id"] = "STRANGER" + numbers.astype(str)
    strangers["contributor_first_name"] = "QUILLON"
    strangers["contributor_name"] = strangers["contributor_last_name"] + ", QUILLON"
    strangers["contributor_street_1"] = (900 + numbers).astype(str) + " NOWHERE LN"
    strangers["contributor_street_2"] = pd.NA
    strangers["contributor_zip"] = strangers["contributor_zip"].str[:5]
    strangers["contributor_employer"] = "ACME WIDGETS"
    strangers["contributor_occupation"] = "TEACHER"
    return strangers


def test_a_stranger_with_a_shared_surname_and_city_changes_no_other_donor():
    raw, earlier_keys = build_golden.read_sample()
    expected = build_golden.read_expected()
    strangers = _strangers(raw, expected)
    output = build_golden.as_text(
        build_golden.clean_sample(pd.concat([raw, strangers], ignore_index=True), earlier_keys)
    )
    others = output[~output["sub_id"].isin(strangers["sub_id"])].reset_index(drop=True)
    assert _changed_rows(expected, others) == []


class StoppedBeforeReadWorkError(Exception):
    """Raised in place of read_work, once its frame is kept."""


def _frame_read_work_receives(monkeypatch, raw: pd.DataFrame, reviewed_rules) -> pd.DataFrame:
    """Return the frame clean passes to read_work."""
    received = []

    def keep_and_stop(df, _work, _categories):
        """Keep the frame and stop."""
        received.append(df.copy())
        raise StoppedBeforeReadWorkError

    with monkeypatch.context() as patch, pytest.raises(StoppedBeforeReadWorkError):
        patch.setattr(work, "read_work", keep_and_stop)
        pipeline.clean(raw, reviewed_rules, {})
    return received[0]


def test_read_work_reads_a_donor_alone_as_among_the_others(monkeypatch):
    reviewed_rules = rules.read_rules()
    categories = rules.get_reviewed_categories(reviewed_rules.filing_corrections)
    raw, _ = build_golden.read_sample()
    expected = build_golden.read_expected()
    before = _frame_read_work_receives(monkeypatch, raw, reviewed_rules)
    donor = before["sub_id"].map(dict(zip(expected["sub_id"], expected["donor_key"], strict=True)))
    employer = before["contributor_employer"].fillna("").str.upper().str.strip()
    donors_per_text = donor[employer.ne("")].groupby(employer[employer.ne("")]).nunique()
    shared = list(donors_per_text[donors_per_text > 1].index)
    assert shared

    whole = before.copy()
    work.read_work(whole, reviewed_rules.work_rules, categories)
    differs = []
    for key in sorted(set(donor[employer.isin(shared)])):
        alone = before[donor.eq(key)].copy()
        work.read_work(alone, reviewed_rules.work_rules, categories)
        among = whole.loc[alone.index, alone.columns]
        if not alone.fillna("").astype(str).equals(among.fillna("").astype(str)):
            differs.append(key)
    assert differs == []
