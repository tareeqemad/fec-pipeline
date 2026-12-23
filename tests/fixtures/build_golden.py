"""Pick the golden sample and write its expected output."""

import argparse
import csv
import io
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fec import clean
from fec.matching import keys
from fec.shared import files, filing_columns, paths, rules

FIXTURES = Path(__file__).resolve().parent
SAMPLE_RAW = FIXTURES / "golden_raw.csv"
SAMPLE_KEYS = FIXTURES / "golden_donor_keys.csv"
EXPECTED = FIXTURES / "golden_expected.csv"

RANDOM_DONORS = 400
RANDOM_SEED = 7
MAX_FILINGS_PER_DONOR = 60


# Return donors whose filed work pair reads two ways.
def _donors_with_ambiguous_work_pairs(cleaned: pd.DataFrame, raw: pd.DataFrame) -> set:
    people = cleaned[cleaned["entity_type"].eq("INDIVIDUAL")]
    filed = raw.set_index("sub_id").reindex(people["sub_id"])
    pair = filed["contributor_employer"].fillna("").str.upper() + "|" + filed["contributor_occupation"].fillna("")
    answer = people["contributor_employer"].fillna("") + "|" + people["contributor_occupation"].fillna("")
    frame = pd.DataFrame({"pair": pair.to_numpy(), "answer": answer.to_numpy(), "donor": people["donor_key"]})
    answers_per_pair = frame.groupby("pair")["answer"].nunique()
    ambiguous = answers_per_pair[answers_per_pair > 1].index
    return set(frame.loc[frame["pair"].isin(ambiguous), "donor"])


# Copy the rows of these filings from one CSV.
def _copy_rows(source: Path, target: Path, sub_ids: set) -> int:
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


# Stop when a sampled donor lacks some of its filings.
def _stop_unless_whole(sub_ids: set, cleaned: pd.DataFrame, keys: pd.DataFrame) -> None:
    for name, keyed in (("cleaned file", cleaned), ("key cache", keys)):
        sampled_keys = set(keyed.loc[keyed["sub_id"].isin(sub_ids), "donor_key"])
        missing = keyed[keyed["donor_key"].isin(sampled_keys) & ~keyed["sub_id"].isin(sub_ids)]
        if len(missing):
            raise SystemExit(
                f"The sample is not whole: {missing['donor_key'].nunique()} donor(s) of the {name} lose "
                f"{len(missing)} filing(s), the first {missing['sub_id'].iloc[0]}"
            )


# Write the raw rows and cached keys of chosen donors.
def pick_sample() -> None:
    raw = files.read_pipeline_csv(paths.RAW_FILINGS)
    cleaned = files.read_pipeline_csv(paths.CLEANED_FILINGS)
    key_cache = files.read_text_csv(paths.DONOR_KEYS_CACHE)
    rule_rows = rules.read_rule_files()
    named = {sub_id for _, sub_id in rules.find_named_filings(rule_rows)}
    filings_per_donor = cleaned["donor_key"].value_counts()
    small = set(filings_per_donor[filings_per_donor <= MAX_FILINGS_PER_DONOR].index)
    donors = _donors_with_ambiguous_work_pairs(cleaned, raw)
    donors |= set(cleaned["donor_key"]) & keys.find_held_keys(rule_rows[paths.IDENTITY_RULES.name])
    donors |= set(cleaned.loc[cleaned["sub_id"].isin(named), "donor_key"].head(300))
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


# Return the sampled raw filings and their earlier keys.
def read_sample() -> tuple[pd.DataFrame, dict]:
    return files.read_pipeline_csv(SAMPLE_RAW), filing_columns.map_donor_keys(files.read_text_csv(SAMPLE_KEYS))


# Run clean on these filings; return the written columns.
def clean_sample(raw: pd.DataFrame, earlier_keys: dict) -> pd.DataFrame:
    resolved, _ = clean.clean_filings(raw, clean.read_rules(), earlier_keys)
    return resolved[list(filing_columns.CLEANED_COLUMNS)].sort_values("sub_id").reset_index(drop=True)


# Run clean on the sample with its earlier donor keys.
def run_sample() -> pd.DataFrame:
    return clean_sample(*read_sample())


# Return the frame as its CSV file shows it.
def as_text(df: pd.DataFrame) -> pd.DataFrame:
    buffer = io.StringIO()
    df.to_csv(buffer, index=False)
    buffer.seek(0)
    return files.read_text_csv(buffer)


# Return the accepted output of the sample, as text.
def read_expected() -> pd.DataFrame:
    return files.read_text_csv(EXPECTED)


# Pick the sample when asked, then write the expected output.
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    task = parser.add_mutually_exclusive_group(required=True)
    task.add_argument("--expected", action="store_true", help="rewrite only the expected output")
    task.add_argument("--pick", action="store_true", help="pick the sample again, then rewrite the expected output")
    if parser.parse_args().pick:
        pick_sample()
    run_sample().to_csv(EXPECTED, index=False)
    print(f"Expected output: {EXPECTED}")


if __name__ == "__main__":
    main()
