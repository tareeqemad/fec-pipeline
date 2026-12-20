"""The quality gates of the cleaned filings."""

import pandas as pd

from fec import common

# A filing dated further ahead than this stops the run.
MOST_DAYS_DATED_AHEAD = 60


def run_quality_gates(df: pd.DataFrame) -> list[str]:
    """Run every quality check and return what broke."""
    issues = []
    for must_hold, breaking in CHECKS:
        broken = df.loc[breaking(df), "sub_id"].fillna("(empty)")
        if len(broken):
            issues.append(f"{must_hold}: {len(broken):,} filing(s) do not, the first {', '.join(broken.head(5))}")
    return issues


def find_rules_without_a_filing(df: pd.DataFrame, named_filings: tuple[tuple[str, str], ...]) -> list[str]:
    """Return the rule rows naming a sub_id not filed."""
    filed = set(df["sub_id"])
    return [
        f"a rule names a sub_id that is not a filing, {place}" for place, sub_id in named_filings if sub_id not in filed
    ]


def _find_not_a_unique_number(df: pd.DataFrame) -> pd.Series:
    """Find sub_ids that are not unique numbers."""
    return ~common.strip_text(df["sub_id"]).str.fullmatch(r"\d+") | df["sub_id"].duplicated()


def _find_unreadable_amount(df: pd.DataFrame) -> pd.Series:
    """Find amounts that are not numbers."""
    return pd.to_numeric(df["contribution_receipt_amount"], errors="coerce").isna()


def _find_unreadable_period(df: pd.DataFrame) -> pd.Series:
    """Find periods that are not numbers."""
    return pd.to_numeric(df["two_year_transaction_period"], errors="coerce").isna()


def _find_unreadable_date(df: pd.DataFrame) -> pd.Series:
    """Find dates that cannot be read."""
    return pd.to_datetime(df["contribution_receipt_date"], errors="coerce").isna()


def _find_dated_ahead(df: pd.DataFrame) -> pd.Series:
    """Find filings dated further ahead than the gate allows."""
    dates = pd.to_datetime(df["contribution_receipt_date"], errors="coerce")
    return dates > pd.Timestamp.now() + pd.Timedelta(days=MOST_DAYS_DATED_AHEAD)


def _find_unknown_committee(df: pd.DataFrame) -> pd.Series:
    """Find committees not in the committee list."""
    return ~common.strip_text(df["recipient_committee"]).isin(common.read_committee_short_names())


def _find_odd_name_characters(df: pd.DataFrame) -> pd.Series:
    """Find name boxes holding characters no name has."""
    full_names = common.strip_text(df["contributor_first_name"]) + " " + common.strip_text(df["contributor_last_name"])
    return full_names.str.contains(r"[`;\[\]@]")


def _find_not_an_employer(df: pd.DataFrame) -> pd.Series:
    """Find employers that are a work status."""
    no_company = (common.STATUS_WORDS | common.MISSING_VALUES) - {""}
    current, previous = common.strip_text(df["contributor_employer"]), common.strip_text(df["previous_employer"])
    return df["entity_type"].eq("INDIVIDUAL") & (current.isin(no_company) | previous.isin(no_company))


# What must hold, and the filings that break it.
CHECKS = (
    ("sub_id is a unique number", _find_not_a_unique_number),
    (
        "transaction_id is unique within a committee (a re-issued filing: run python pull.py --full)",
        lambda df: df.duplicated(["recipient_committee", "transaction_id"]),
    ),
    ("every contribution has a readable amount", _find_unreadable_amount),
    ("every contribution has a readable date", _find_unreadable_date),
    (f"no contribution is dated more than {MOST_DAYS_DATED_AHEAD} days ahead", _find_dated_ahead),
    ("every two-year period is a number", _find_unreadable_period),
    ("the recipient is a committee of data/reference/committees.csv", _find_unknown_committee),
    ("no name holds ` ; [ ] or @", _find_odd_name_characters),
    ("every filing has a last name", lambda df: common.strip_text(df["contributor_last_name"]).eq("")),
    ("every ZIP is five digits or empty", lambda df: ~common.fill_text(df["contributor_zip"]).str.fullmatch(r"\d{5}|")),
    ("every filing has an entity type, the FEC's code or a reviewed row's", lambda df: df["entity_type"].isna()),
    ("an employer or previous employer is not a work status or no answer", _find_not_an_employer),
)
