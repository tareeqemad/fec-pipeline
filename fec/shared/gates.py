"""The quality gates of the cleaned filings."""

import pandas as pd

from fec.shared import committee_list, files, paths, rules, word_lists

# A filing dated further ahead than this stops the run.
_MOST_DAYS_DATED_AHEAD = 60


# Run every quality check and return what broke.
def run_quality_gates(df: pd.DataFrame) -> list[str]:
    issues = []
    for must_hold, breaking in CHECKS:
        broken = df.loc[breaking(df), "sub_id"]
        if len(broken):
            issues.append(f"{must_hold}: {len(broken):,} filing(s) do not, the first {', '.join(broken.head(5))}")
    return issues


# Find sub_ids that are not unique numbers.
def _find_bad_sub_ids(df: pd.DataFrame) -> pd.Series:
    return ~df["sub_id"].str.fullmatch(r"\d+") | df["sub_id"].duplicated()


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
    return dates > pd.Timestamp.now() + pd.Timedelta(days=_MOST_DAYS_DATED_AHEAD)


# Find committees not in the committee list.
def _find_bad_committees(df: pd.DataFrame) -> pd.Series:
    return ~df["recipient_committee"].isin(committee_list.read_committee_short_names())


# Find name boxes holding characters no name has.
def _find_bad_names(df: pd.DataFrame) -> pd.Series:
    return (df["contributor_first_name"] + " " + df["contributor_last_name"]).str.contains(r"[`;\[\]@]")


# Find donors shown under two names.
def _find_two_names(df: pd.DataFrame) -> pd.Series:
    shown = df[["donor_key", "contributor_first_name", "contributor_last_name"]].drop_duplicates()
    return df["donor_key"].isin(shown.loc[shown["donor_key"].duplicated(), "donor_key"])


# Find employers that are a work status.
def _find_bad_employers(df: pd.DataFrame) -> pd.Series:
    no_company = (word_lists.STATUS_WORDS | word_lists.MISSING_VALUES) - {""}
    named = df["contributor_employer"].isin(no_company) | df["previous_employer"].isin(no_company)
    return df["entity_type"].eq("INDIVIDUAL") & named


# Detect inconsistent committee keys or reassigned beneficiary IDs.
def _find_bad_payers(df: pd.DataFrame) -> pd.Series:
    committee = df["entity_type"].eq("COMMITTEE/PAC")
    payer = df["contributor_committee_id"]
    expected = payer.where(payer.ne(""), "held-" + df["sub_id"])
    same_role = payer.eq(df["reported_committee_id"]) | payer.eq(df["earmarked_committee_id"])
    unexplained = payer.ne(df["fec_contributor_id"]) & df["payer_evidence_id"].eq("")
    return (
        (committee & df["donor_key"].ne(expected))
        | (payer.ne("") & (~committee | same_role | unexplained))
        | (payer.eq("") & df["payer_evidence_id"].ne(""))
        | (~committee & df["donor_key"].str.startswith("held-"))
    )


# Require coherent destination status even for incomplete earmarks.
def _find_bad_destinations(df: pd.DataFrame) -> pd.Series:
    status = df["resolution_status"]
    target = df["earmarked_committee_id"]
    reported = df["reported_committee_id"]
    return (
        ~status.isin(["none", "held", "verified", "reported"])
        | (status.isin(["reported", "verified"]) != target.ne(""))
        | (status.eq("reported") & target.ne(reported))
        | (status.eq("none") & reported.ne(""))
        | (status.eq("verified") != df["destination_evidence_id"].ne(""))
    )


# Reject assignments outside the registered cycle or filing dates.
def _find_inactive_committees(df: pd.DataFrame) -> pd.Series:
    history = {(r["committee_id"], r["election_cycle"]): r for r in files.read_rows(paths.COMMITTEE_HISTORY)}
    day = df["contribution_receipt_date"].astype(str).str[:10]
    cycle = df["two_year_transaction_period"].astype(str)
    invalid = pd.Series(False, index=df.index)
    for column in ("contributor_committee_id", "earmarked_committee_id"):
        for i, number, period, date in zip(df.index, df[column], cycle, day, strict=True):
            if number:
                record = history.get((number, period))
                if not record or not record["first_filing"] <= date <= record["last_filing"]:
                    invalid.at[i] = True
    return invalid


# Require each decision to match its reviewed receipt.
def _find_bad_evidence(df: pd.DataFrame) -> pd.Series:
    rows = rules.read_rule_rows(paths.COMMITTEE_RULES)
    recipients = {name: number for number, name in committee_list.map_committee_names().items()}
    invalid = pd.Series(False, index=df.index)
    for role, column in (("payer", "contributor_committee_id"), ("destination", "earmarked_committee_id")):
        reviews = {row["sub_id"]: row for row in rules.select_action_rows(rows, role)}
        evidence = df[role + "_evidence_id"]
        for i in df.index[evidence.ne("") | df["sub_id"].isin(reviews)]:
            review = reviews.get(df.at[i, "sub_id"])
            row = df.loc[i]
            recipient = recipients.get(row.recipient_committee, "")
            if (
                not review
                or evidence.at[i] != review["evidence_id"]
                or row[column] != review["committee_id"]
                or not rules.matches_committee_review(review, row, recipient, row.reported_committee_id)
            ):
                invalid.at[i] = True
    return invalid


# What must hold, and the filings that break it.
CHECKS = (
    ("sub_id is a unique number", _find_bad_sub_ids),
    (
        "transaction_id is unique within a committee (a re-issued filing: run python pull.py --full)",
        lambda df: df.duplicated(["recipient_committee", "transaction_id"]),
    ),
    ("every contribution has a readable amount", _find_bad_amounts),
    ("every contribution has a readable date", _find_bad_dates),
    (f"no contribution is dated more than {_MOST_DAYS_DATED_AHEAD} days ahead", _find_future_dates),
    ("every two-year period is a number", _find_bad_periods),
    ("the recipient is a committee of data/reference/committees.csv", _find_bad_committees),
    ("no name holds ` ; [ ] or @", _find_bad_names),
    ("every filing has a last name", lambda df: df["contributor_last_name"].eq("")),
    ("every donor is shown under one name", _find_two_names),
    ("every ZIP is five digits or empty", lambda df: ~df["contributor_zip"].str.fullmatch(r"\d{5}|")),
    ("every filing has an entity type, the FEC's code or a reviewed row's", lambda df: df["entity_type"].eq("")),
    ("an employer or previous employer is not a work status or no answer", _find_bad_employers),
    ("every filing retains its FEC line", lambda df: df["fec_line_number"].eq("")),
    ("committee keys match the resolved payer", _find_bad_payers),
    ("earmarks carry consistent destination status", _find_bad_destinations),
    ("registered committees cover the receipt date and cycle", _find_inactive_committees),
    ("committee assignments match reviewed evidence", _find_bad_evidence),
)
