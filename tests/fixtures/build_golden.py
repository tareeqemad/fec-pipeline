"""Build the golden sample for tests/test_golden.py.

Run: python tests/fixtures/build_golden.py           pick the sample and write the expected output
     python tests/fixtures/build_golden.py --expected rewrite only the expected output, after a change
                                                      whose differences were read and accepted

The sample is whole donors, never single filings: matching and the choice of one name per donor read a
donor's other filings. It holds the cases most likely to break: work pairs whose answer depends on the
donor, held filings, rows touched by reviewed corrections, foreign addresses, retired
donors, committees and organisations, and a fixed random set of other donors.
"""

import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fec.common.files import read_pipeline_csv
from fec.common.settings import CLEANED_CSV, DONOR_KEYS_CSV, RAW_CSV, RULES_DIR

FIXTURES = Path(__file__).resolve().parent
SAMPLE_RAW = FIXTURES / "golden_raw.csv"
SAMPLE_KEYS = FIXTURES / "golden_donor_keys.csv"
EXPECTED = FIXTURES / "golden_expected.csv"

RANDOM_DONORS = 400
RANDOM_SEED = 7
# A committee files thousands of times; a donor with more filings than this is left out, to keep the sample small.
MAX_FILINGS_PER_DONOR = 60


def _donors_with_ambiguous_work_pairs(cleaned: pd.DataFrame, raw: pd.DataFrame) -> set:
    people = cleaned[cleaned["entity_type"].eq("INDIVIDUAL")]
    filed = raw.set_index("sub_id").reindex(people["sub_id"])
    pair = filed["contributor_employer"].fillna("").str.upper() + "|" + filed["contributor_occupation"].fillna("")
    answer = people["contributor_employer"].fillna("") + "|" + people["contributor_occupation"].fillna("")
    frame = pd.DataFrame({"pair": pair.to_numpy(), "answer": answer.to_numpy(), "donor": people["donor_key"]})
    answers_per_pair = frame.groupby("pair")["answer"].nunique()
    ambiguous = answers_per_pair[answers_per_pair > 1].index
    return set(frame.loc[frame["pair"].isin(ambiguous), "donor"])


def _sub_ids_named_in_rules() -> set:
    named = set()
    for path in RULES_DIR.glob("*.csv"):
        rules = pd.read_csv(path, dtype=str, keep_default_na=False)
        for column in ("sub_id", "anchor_sub_id"):
            if column in rules.columns:
                named |= set(rules[column]) - {""}
    return named


def pick_sample() -> None:
    """Write the raw rows and earlier donor keys of the chosen donors."""
    raw = read_pipeline_csv(RAW_CSV)
    cleaned = read_pipeline_csv(CLEANED_CSV)
    filings_per_donor = cleaned["donor_key"].value_counts()
    small = set(filings_per_donor[filings_per_donor <= MAX_FILINGS_PER_DONOR].index)
    donors = _donors_with_ambiguous_work_pairs(cleaned, raw)
    donors |= set(cleaned.loc[cleaned["identity_status"].ne("confirmed"), "donor_key"])
    donors |= set(cleaned.loc[cleaned["sub_id"].isin(_sub_ids_named_in_rules()), "donor_key"].head(300))
    donors |= set(cleaned.loc[cleaned["previous_employer"].fillna("").ne(""), "donor_key"].drop_duplicates().head(80))
    donors |= set(cleaned.loc[cleaned["contributor_state"].isna(), "donor_key"].drop_duplicates().head(40))
    for entity in ("COMMITTEE/PAC", "ORGANIZATION"):
        donors |= set(cleaned.loc[cleaned["entity_type"].eq(entity), "donor_key"].drop_duplicates().head(40))
    donors &= small
    others = cleaned.loc[~cleaned["donor_key"].isin(donors) & cleaned["donor_key"].isin(small), "donor_key"]
    donors |= set(others.drop_duplicates().sample(RANDOM_DONORS, random_state=RANDOM_SEED))
    sub_ids = set(cleaned.loc[cleaned["donor_key"].isin(donors), "sub_id"])
    sample = raw[raw["sub_id"].isin(sub_ids)]
    sample.to_csv(SAMPLE_RAW, index=False)
    keys = pd.read_csv(DONOR_KEYS_CSV, dtype=str, keep_default_na=False)
    keys[keys["sub_id"].isin(sub_ids)].to_csv(SAMPLE_KEYS, index=False)
    print(f"Sample: {len(sample):,} filings of {len(donors):,} donors")


def run_sample() -> pd.DataFrame:
    """Run clean on the sample, in memory: nothing under data/ is written."""
    from fec.cleaning.pipeline import clean_and_match
    from fec.cleaning.work.previous_employer import resolve_employers
    from fec.common.columns import CLEAN_COLUMNS
    from fec.rules import read_rules

    raw = read_pipeline_csv(SAMPLE_RAW)
    keys = pd.read_csv(SAMPLE_KEYS, dtype=str, keep_default_na=False)
    earlier_keys = dict(zip(keys["sub_id"], keys["donor_key"], strict=True))
    rules = read_rules()
    cleaned = clean_and_match(raw, rules, earlier_keys=earlier_keys)
    resolved = resolve_employers(cleaned, rules.previous_employers, rules.work)[[*CLEAN_COLUMNS, "employer_status"]]
    return resolved.sort_values("sub_id").reset_index(drop=True)


def main() -> None:
    """Pick the sample (unless --expected), then write the expected output."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--expected", action="store_true", help="rewrite only the expected output")
    if not parser.parse_args().expected:
        pick_sample()
    run_sample().to_csv(EXPECTED, index=False)
    print(f"Expected output: {EXPECTED}")


if __name__ == "__main__":
    main()
