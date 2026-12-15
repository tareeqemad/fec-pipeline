"""What the cleaning must not depend on, measured on the golden sample (tests/fixtures).

The order of the rows, the key cache, a stranger in the file and the other donors' filings must not change what is
written for a donor. A property that does not hold today is marked xfail, strict, with the cases measured on
2026-12-15: when a later change makes it hold, the test turns red until the mark is taken off.
"""

import pandas as pd
import pytest

from fec.cleaning import pipeline as cleaning_pipeline
from fec.cleaning.work.employer_status import is_real_employer
from fec.cleaning.work.work_fields import read_work
from fec.rules import read_rules
from tests.fixtures.build_golden import as_text, clean_sample, read_expected, read_sample

# One stranger for each of this many surnames of the sample.
STRANGERS = 300


def _changed_rows(expected: pd.DataFrame, actual: pd.DataFrame) -> list[str]:
    changed = expected.ne(actual)
    rows = changed.index[changed.any(axis=1)]
    return [f"{expected.at[row, 'contributor_name']} {expected.at[row, 'sub_id']}" for row in rows]


def _donors(output: pd.DataFrame) -> set[frozenset]:
    return {frozenset(sub_ids) for _, sub_ids in output.groupby("donor_key")["sub_id"]}


@pytest.mark.xfail(
    strict=True,
    reason="HELLRING, LAWRENCE: 5 filings take another key and the name LARRY when the rows come in reverse order",
)
def test_the_order_of_the_rows_changes_nothing():
    raw, earlier_keys = read_sample()
    reversed_raw = raw.iloc[::-1].reset_index(drop=True)
    assert _changed_rows(read_expected(), as_text(clean_sample(reversed_raw, earlier_keys))) == []


@pytest.mark.xfail(
    strict=True,
    reason="without the key cache KANE, STEVEN (3 filings) and PRICE, BRIAN (30) split in two, and GAHFI, ALBERT "
    "is written GAHFI, MENACHEM ALBERT on 3 filings and GAHFI, ALBERT MENACHEM on 1",
)
def test_without_the_key_cache_the_donors_and_their_names_are_the_same():
    raw, _ = read_sample()
    expected = read_expected()
    actual = as_text(clean_sample(raw, {}))
    assert _donors(actual) == _donors(expected)
    renamed = expected["contributor_name"].ne(actual["contributor_name"])
    assert list(expected.loc[renamed, "sub_id"]) == []


def _strangers(raw: pd.DataFrame, expected: pd.DataFrame) -> pd.DataFrame:
    # A person nobody filed: one filing of a sampled donor, under another first name, street and job.
    people = expected[
        expected["entity_type"].eq("INDIVIDUAL")
        & expected["identity_status"].eq("confirmed")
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


@pytest.mark.xfail(
    strict=True,
    reason="a stranger in the same ZIP moves the city of ALTHEIM, MARC (9 filings, GREAT NECK to LAKE SUCCESS), "
    "NEMES, ALAN (3, UNIVERSITY CITY to SAINT LOUIS) and GANZ, CHARLES (2, SANDY SPRINGS to ATLANTA)",
)
def test_a_stranger_with_a_shared_surname_and_city_changes_no_other_donor():
    raw, earlier_keys = read_sample()
    expected = read_expected()
    strangers = _strangers(raw, expected)
    output = as_text(clean_sample(pd.concat([raw, strangers], ignore_index=True), earlier_keys))
    others = output[~output["sub_id"].isin(strangers["sub_id"])].reset_index(drop=True)
    assert _changed_rows(expected, others) == []


class StoppedBeforeReadWorkError(Exception):
    """Raised in place of read_work, once the frame it receives is kept."""


def _frame_read_work_receives(monkeypatch, raw: pd.DataFrame, rules) -> pd.DataFrame:
    received = []

    def keep_and_stop(df, _work):
        received.append(df.copy())
        raise StoppedBeforeReadWorkError

    monkeypatch.setattr(cleaning_pipeline, "read_work", keep_and_stop)
    with pytest.raises(StoppedBeforeReadWorkError):
        cleaning_pipeline.clean_records(raw, rules)
    return received[0]


def test_read_work_reads_a_donor_alone_as_among_the_others(monkeypatch):
    # read_work sees the other filings only through the count of filers who name one employer text, so the
    # donors read alone are those who file a real employer text another donor of the sample also files.
    rules = read_rules()
    raw, _ = read_sample()
    expected = read_expected()
    before = _frame_read_work_receives(monkeypatch, raw, rules)
    donor = before["sub_id"].map(dict(zip(expected["sub_id"], expected["donor_key"], strict=True)))
    employer = before["contributor_employer"].fillna("").str.upper().str.strip()
    donors_per_text = donor[employer.ne("")].groupby(employer[employer.ne("")]).nunique()
    shared = [text for text in donors_per_text[donors_per_text > 1].index if is_real_employer(text)]
    assert shared

    whole = before.copy()
    read_work(whole, rules.work)
    differs = []
    for key in sorted(set(donor[employer.isin(shared)])):
        alone = before[donor.eq(key)].copy()
        read_work(alone, rules.work)
        among = whole.loc[alone.index, alone.columns]
        if not alone.fillna("").astype(str).equals(among.fillna("").astype(str)):
            differs.append(key)
    assert differs == []
