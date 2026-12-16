"""Pick the golden sample and write its expected output."""

import argparse
import csv
import io
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fec import common, paths, rules
from fec.clean import pipeline
from fec.match import keys

FIXTURES = Path(__file__).resolve().parent
SAMPLE_RAW = FIXTURES / "golden_raw.csv"
SAMPLE_KEYS = FIXTURES / "golden_donor_keys.csv"
EXPECTED = FIXTURES / "golden_expected.csv"

RANDOM_DONORS = 400
RANDOM_SEED = 7
MAX_FILINGS_PER_DONOR = 60


def _donors_with_ambiguous_work_pairs(cleaned: pd.DataFrame, raw: pd.DataFrame) -> set:
    """Return donors whose filed work pair reads two ways."""
    people = cleaned[cleaned["entity_type"].eq("INDIVIDUAL")]
    filed = raw.set_index("sub_id").reindex(people["sub_id"])
    pair = filed["contributor_employer"].fillna("").str.upper() + "|" + filed["contributor_occupation"].fillna("")
    answer = people["contributor_employer"].fillna("") + "|" + people["contributor_occupation"].fillna("")
    frame = pd.DataFrame({"pair": pair.to_numpy(), "answer": answer.to_numpy(), "donor": people["donor_key"]})
    answers_per_pair = frame.groupby("pair")["answer"].nunique()
    ambiguous = answers_per_pair[answers_per_pair > 1].index
    return set(frame.loc[frame["pair"].isin(ambiguous), "donor"])


def _sub_ids_named_in_rules() -> set:
    """Return the sub_ids the rule files name."""
    named = set()
    for path in paths.RULES_DIR.glob("*.csv"):
        reviewed_rules = pd.read_csv(path, dtype=str, keep_default_na=False)
        for column in common.RULE_SUB_ID_COLUMNS:
            if column in reviewed_rules.columns:
                named |= set(reviewed_rules[column]) - {""}
    return named


def _copy_rows(source: Path, target: Path, sub_ids: set) -> int:
    """Copy the rows of these filings from one CSV."""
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
    """Stop when a sampled donor lacks some of its filings."""
    for name, keyed in (("cleaned file", cleaned), ("key cache", keys)):
        sampled_keys = set(keyed.loc[keyed["sub_id"].isin(sub_ids), "donor_key"])
        missing = keyed[keyed["donor_key"].isin(sampled_keys) & ~keyed["sub_id"].isin(sub_ids)]
        if len(missing):
            raise SystemExit(
                f"The sample is not whole: {missing['donor_key'].nunique()} donor(s) of the {name} lose "
                f"{len(missing)} filing(s), the first {missing['sub_id'].iloc[0]}"
            )


def pick_sample() -> None:
    """Write the raw rows and cached keys of chosen donors."""
    raw = common.read_pipeline_csv(paths.RAW_FILINGS)
    cleaned = common.read_pipeline_csv(paths.CLEANED_FILINGS)
    key_cache = pd.read_csv(paths.DONOR_KEYS_CACHE, dtype=str, keep_default_na=False)
    filings_per_donor = cleaned["donor_key"].value_counts()
    small = set(filings_per_donor[filings_per_donor <= MAX_FILINGS_PER_DONOR].index)
    donors = _donors_with_ambiguous_work_pairs(cleaned, raw)
    donors |= set(cleaned["donor_key"]) & keys.find_held_keys(rules.read_rules().identity)
    donors |= set(cleaned.loc[cleaned["sub_id"].isin(_sub_ids_named_in_rules()), "donor_key"].head(300))
    donors |= set(cleaned.loc[cleaned["previous_employer"].fillna("").ne(""), "donor_key"].drop_duplicates().head(80))
    donors |= set(cleaned.loc[cleaned["contributor_state"].isna(), "donor_key"].drop_duplicates().head(40))
    for entity in ("COMMITTEE/PAC", "ORGANIZATION"):
        donors |= set(cleaned.loc[cleaned["entity_type"].eq(entity), "donor_key"].drop_duplicates().head(40))
    donors &= small
    others = cleaned.loc[~cleaned["donor_key"].isin(donors) & cleaned["donor_key"].isin(small), "donor_key"]
    donors |= set(others.drop_duplicates().sample(RANDOM_DONORS, random_state=RANDOM_SEED))
    sub_ids = set(cleaned.loc[cleaned["donor_key"].isin(donors), "sub_id"])
    _stop_unless_whole(sub_ids, cleaned, key_cache)
    filings = _copy_rows(paths.RAW_FILINGS, SAMPLE_RAW, sub_ids)
    _copy_rows(paths.DONOR_KEYS_CACHE, SAMPLE_KEYS, sub_ids)
    print(f"Sample: {filings:,} filings of {len(donors):,} donors")


def read_sample() -> tuple[pd.DataFrame, dict]:
    """Return the sampled raw filings and their earlier keys."""
    raw = common.read_pipeline_csv(SAMPLE_RAW)
    key_cache = pd.read_csv(SAMPLE_KEYS, dtype=str, keep_default_na=False)
    return raw, dict(zip(key_cache["sub_id"], key_cache["donor_key"], strict=True))


def clean_sample(raw: pd.DataFrame, earlier_keys: dict) -> pd.DataFrame:
    """Run clean on these filings; return the written columns."""
    _, resolved, _ = pipeline.clean(raw, rules.read_rules(), earlier_keys)
    return resolved[list(common.CLEANED_COLUMNS)].sort_values("sub_id").reset_index(drop=True)


def run_sample() -> pd.DataFrame:
    """Run clean on the sample with its earlier donor keys."""
    return clean_sample(*read_sample())


def as_text(df: pd.DataFrame) -> pd.DataFrame:
    """Return the frame as its CSV file shows it."""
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
