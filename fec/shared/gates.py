"""The quality gates of the cleaned filings."""

import pandas as pd

from fec.shared import committee_list, files, paths, text_tools, word_lists

# A filing dated further ahead than this stops the run.
MOST_DAYS_DATED_AHEAD = 60


# Run every quality check and return what broke.
def run_quality_gates(df: pd.DataFrame) -> list[str]:
    issues = []
    for must_hold, breaking in CHECKS:
        broken = df.loc[breaking(df), "sub_id"].fillna("(empty)")
        if len(broken):
            issues.append(f"{must_hold}: {len(broken):,} filing(s) do not, the first {', '.join(broken.head(5))}")
    return issues


# Find sub_ids that are not unique numbers.
def _find_bad_sub_ids(df: pd.DataFrame) -> pd.Series:
    return ~text_tools.strip_text(df["sub_id"]).str.fullmatch(r"\d+") | df["sub_id"].duplicated()


# Find amounts that are not numbers.
def _find_bad_amounts(df: pd.DataFrame) -> pd.Series:
    return pd.to_numeric(df["contribution_receipt_amount"], errors="coerce").isna()


# Find periods that are not numbers.
def _find_bad_periods(df: pd.DataFrame) -> pd.Series:
    return pd.to_numeric(df["two_year_transaction_period"], errors="coerce").isna()


# Find dates that cannot be read.
def _find_bad_dates(df: pd.DataFrame) -> pd.Series:
    return pd.to_datetime(df["contribution_receipt_date"], errors="coerce").isna()


# Find filings dated further ahead than the gate allows.
def _find_future_dates(df: pd.DataFrame) -> pd.Series:
    dates = pd.to_datetime(df["contribution_receipt_date"], errors="coerce")
    return dates > pd.Timestamp.now() + pd.Timedelta(days=MOST_DAYS_DATED_AHEAD)


# Find committees not in the committee list.
def _find_bad_committees(df: pd.DataFrame) -> pd.Series:
    return ~text_tools.strip_text(df["recipient_committee"]).isin(committee_list.read_committee_short_names())


# Find name boxes holding characters no name has.
def _find_bad_names(df: pd.DataFrame) -> pd.Series:
    full_names = (
        text_tools.strip_text(df["contributor_first_name"]) + " " + text_tools.strip_text(df["contributor_last_name"])
    )
    return full_names.str.contains(r"[`;\[\]@]")


# Find donors shown under two names.
def _find_two_names(df: pd.DataFrame) -> pd.Series:
    shown = df[["donor_key", "contributor_first_name", "contributor_last_name"]].drop_duplicates()
    return df["donor_key"].isin(shown.loc[shown["donor_key"].duplicated(), "donor_key"])


# Find employers that are a work status.
def _find_bad_employers(df: pd.DataFrame) -> pd.Series:
    no_company = (word_lists.STATUS_WORDS | word_lists.MISSING_VALUES) - {""}
    current, previous = (
        text_tools.strip_text(df["contributor_employer"]),
        text_tools.strip_text(df["previous_employer"]),
    )
    return df["entity_type"].eq("INDIVIDUAL") & (current.isin(no_company) | previous.isin(no_company))


# Find earmarks for a campaign nobody looked up.
def _find_unlisted_campaigns(df: pd.DataFrame) -> pd.Series:
    listed = {row["committee_id"] for row in files.read_rows(paths.EARMARKED_COMMITTEES)}
    return ~text_tools.fill_text(df["earmarked_committee_id"]).isin(listed | {""})


# What must hold, and the filings that break it.
CHECKS = (
    ("sub_id is a unique number", _find_bad_sub_ids),
    (
        "transaction_id is unique within a committee (a re-issued filing: run python pull.py --full)",
        lambda df: df.duplicated(["recipient_committee", "transaction_id"]),
    ),
    ("every contribution has a readable amount", _find_bad_amounts),
    ("every contribution has a readable date", _find_bad_dates),
    (f"no contribution is dated more than {MOST_DAYS_DATED_AHEAD} days ahead", _find_future_dates),
    ("every two-year period is a number", _find_bad_periods),
    ("the recipient is a committee of data/reference/committees.csv", _find_bad_committees),
    ("no name holds ` ; [ ] or @", _find_bad_names),
    ("every filing has a last name", lambda df: text_tools.strip_text(df["contributor_last_name"]).eq("")),
    ("every donor is shown under one name", _find_two_names),
    (
        "every ZIP is five digits or empty",
        lambda df: ~text_tools.fill_text(df["contributor_zip"]).str.fullmatch(r"\d{5}|"),
    ),
    ("every filing has an entity type, the FEC's code or a reviewed row's", lambda df: df["entity_type"].isna()),
    ("an employer or previous employer is not a work status or no answer", _find_bad_employers),
    (
        "an earmarked campaign is in data/reference/earmarked_committees.csv (run python pull.py)",
        _find_unlisted_campaigns,
    ),
)
