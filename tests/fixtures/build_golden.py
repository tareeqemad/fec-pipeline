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
import csv
import io
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fec.common.columns import RULE_SUB_ID_COLUMNS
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
        for column in RULE_SUB_ID_COLUMNS:
            if column in rules.columns:
                named |= set(rules[column]) - {""}
    return named


def _copy_rows(source: Path, target: Path, sub_ids: set) -> int:
    # Through the csv module, line for line: a pandas round trip would write 100.0 for 100.00 and empty N/A.
    with open(source, encoding="utf-8", newline="") as reading, open(target, "w", encoding="utf-8", newline="") as out:
        rows = csv.reader(reading)
        writer = csv.writer(out, lineterminator="\n")
        header = next(rows)
        writer.writerow(header)
        sub_id_column = header.index("sub_id")
        copied = 0
        for row in rows:
            if row[sub_id_column] in sub_ids:
                writer.writerow(row)
                copied += 1
    return copied


def _stop_unless_whole(sub_ids: set, cleaned: pd.DataFrame, keys: pd.DataFrame) -> None:
    # A donor is whole when every filing of its key, in the cleaned file and in the key cache, is in the sample.
    for name, keyed in (("cleaned file", cleaned), ("key cache", keys)):
        sampled_keys = set(keyed.loc[keyed["sub_id"].isin(sub_ids), "donor_key"])
        missing = keyed[keyed["donor_key"].isin(sampled_keys) & ~keyed["sub_id"].isin(sub_ids)]
        if len(missing):
            raise SystemExit(
                f"The sample is not whole: {missing['donor_key'].nunique()} donor(s) of the {name} lose "
                f"{len(missing)} filing(s), the first {missing['sub_id'].iloc[0]}"
            )


def pick_sample() -> None:
    """Write the raw rows and the donor keys of the key cache, unchanged, of the chosen donors."""
    raw = read_pipeline_csv(RAW_CSV)
    cleaned = read_pipeline_csv(CLEANED_CSV)
    keys = pd.read_csv(DONOR_KEYS_CSV, dtype=str, keep_default_na=False)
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
    _stop_unless_whole(sub_ids, cleaned, keys)
    filings = _copy_rows(RAW_CSV, SAMPLE_RAW, sub_ids)
    _copy_rows(DONOR_KEYS_CSV, SAMPLE_KEYS, sub_ids)
    print(f"Sample: {filings:,} filings of {len(donors):,} donors")


def read_sample() -> tuple[pd.DataFrame, dict]:
    """Return the sampled raw filings and their earlier donor keys, {sub_id: donor_key}."""
    raw = read_pipeline_csv(SAMPLE_RAW)
    keys = pd.read_csv(SAMPLE_KEYS, dtype=str, keep_default_na=False)
    return raw, dict(zip(keys["sub_id"], keys["donor_key"], strict=True))


def clean_sample(raw: pd.DataFrame, earlier_keys: dict) -> pd.DataFrame:
    """Run clean on these filings, in memory: nothing under data/ is written."""
    from fec.cleaning.pipeline import clean_and_match
    from fec.cleaning.work.previous_employer import resolve_employers
    from fec.common.columns import CLEAN_COLUMNS
    from fec.rules import read_rules

    rules = read_rules()
    cleaned = clean_and_match(raw, rules, earlier_keys=earlier_keys)
    resolved = resolve_employers(cleaned, rules.previous_employers, rules.work)[list(CLEAN_COLUMNS)]
    return resolved.sort_values("sub_id").reset_index(drop=True)


def run_sample() -> pd.DataFrame:
    """Run clean on the sample with its earlier donor keys."""
    return clean_sample(*read_sample())


def as_text(df: pd.DataFrame) -> pd.DataFrame:
    """Return the frame as the CSV file shows it, so a date or a number compares as written."""
    buffer = io.StringIO()
    df.to_csv(buffer, index=False)
    buffer.seek(0)
    return pd.read_csv(buffer, dtype=str, keep_default_na=False)


def read_expected() -> pd.DataFrame:
    """Return the accepted output of the sample, as text."""
    return pd.read_csv(EXPECTED, dtype=str, keep_default_na=False)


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
