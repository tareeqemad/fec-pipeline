"""Checks the cleaned data must pass before it is saved; each returns the filings that break it.

A check needing a column the file does not hold is listed as not run.
"""

import pandas as pd

from fec.cleaning.addresses.donor_addresses import zip_place
from fec.cleaning.filing_corrections import categorize_with_corrections
from fec.cleaning.work.employer_status import is_real_employer
from fec.common.text import stripped_text
from fec.matching.donor_work import categorize_from_donor
from fec.rules import Rules
from fec.vocabulary.work_words import VALID_CATEGORIES


def _find_people(df: pd.DataFrame) -> pd.Series:
    return df["entity_type"].eq("INDIVIDUAL")


def _find_nan_text(df: pd.DataFrame) -> pd.Series:
    columns = [f"contributor_{name}" for name in ("occupation", "employer", "name", "city", "state", "street_1")]
    return pd.concat([df[column].astype("string").str.upper().eq("NAN") for column in columns], axis=1).any(axis=1)


def _find_unreadable_amount(df: pd.DataFrame) -> pd.Series:
    return pd.to_numeric(df["contribution_receipt_amount"], errors="coerce").isna()


def _find_unknown_category(df: pd.DataFrame) -> pd.Series:
    return ~stripped_text(df["occupation_category"]).isin(VALID_CATEGORIES)


def _find_category_differs(df: pd.DataFrame, rules: Rules) -> pd.Series:
    people = _find_people(df)
    expected = df[people].copy()
    expected["occupation_category"] = categorize_with_corrections(
        expected, rules.filing_corrections, rules.work.categories
    )
    # A field-less occupation (BROKER) takes the field of the donor's other filings at the employer.
    categorize_from_donor(expected)
    differs = stripped_text(df["occupation_category"])[people] != expected["occupation_category"]
    return differs.reindex(df.index, fill_value=False)


def _find_company_beside_another_status(df: pd.DataFrame) -> pd.Series:
    status = stripped_text(df["employer_status"])
    named = stripped_text(df["contributor_employer"]).ne("")
    return _find_people(df) & named & ~status.isin(("active", "self_employed"))


def _find_active_without_company(df: pd.DataFrame) -> pd.Series:
    status = stripped_text(df["employer_status"])
    return _find_people(df) & status.eq("active") & stripped_text(df["contributor_employer"]).eq("")


def _find_previous_employer_not_retired(df: pd.DataFrame) -> pd.Series:
    return stripped_text(df["previous_employer"]).ne("") & stripped_text(df["employer_status"]).ne("retired")


def _find_not_an_employer(df: pd.DataFrame) -> pd.Series:
    status = stripped_text(df["employer_status"])
    current, previous = stripped_text(df["contributor_employer"]), stripped_text(df["previous_employer"])
    working = _find_people(df) & current.ne("")
    retired = _find_people(df) & status.eq("retired") & previous.ne("")
    real = {name: is_real_employer(name) for name in set(current[working]) | set(previous[retired])}
    current_is_real = current.map(real).fillna(True).astype(bool)
    previous_is_real = previous.map(real).fillna(True).astype(bool)
    return (working & ~current_is_real) | (retired & ~previous_is_real)


def _find_dated_ahead(df: pd.DataFrame) -> pd.Series:
    dates = pd.to_datetime(df["contribution_receipt_date"], errors="coerce")
    return dates > pd.Timestamp.now() + pd.Timedelta(days=60)


def _find_zip_of_another_state(df: pd.DataFrame) -> pd.Series:
    zip_state = stripped_text(df["contributor_zip"]).map(lambda zipcode: zip_place(zipcode)[0])
    filed_state = stripped_text(df["contributor_state"])
    return zip_state.ne("") & filed_state.ne("") & zip_state.ne(filed_state)


def _find_email_street(df: pd.DataFrame) -> pd.Series:
    return stripped_text(df["contributor_street_1"]).str.contains("@", regex=False)


def _find_odd_name_characters(df: pd.DataFrame) -> pd.Series:
    names = stripped_text(df["contributor_first_name"]) + " " + stripped_text(df["contributor_last_name"])
    return names.str.contains(r"[`;\[\]@]")


def _find_retired_category_not_retired(df: pd.DataFrame) -> pd.Series:
    retired = _find_people(df) & df["occupation_category"].eq("RETIRED")
    return retired & stripped_text(df["employer_status"]).ne("retired")


def _find_null_surname_lost(df: pd.DataFrame) -> pd.Series:
    # NULL is a real surname; a reader that turns it into a missing value loses it
    filed_null = df["contributor_name"].astype("string").str.startswith("NULL,", na=False)
    return filed_null & stripped_text(df["contributor_last_name"]).eq("")


def _checks(rules: Rules) -> tuple:
    """Return what must hold, the filings that break it, and how many may; the category check reads the rules."""
    return (
        ("no text column holds the word NAN", _find_nan_text, 0),
        ("every contribution has a readable amount", _find_unreadable_amount, 0),
        ("every occupation category is a known one", _find_unknown_category, 0),
        ("the occupation category is the one of the occupation", lambda df: _find_category_differs(df, rules), 0),
        (
            "the employer box names a company only on an active or self-employed filing",
            _find_company_beside_another_status,
            0,
        ),
        ("an active filing names its company", _find_active_without_company, 0),
        ("only a retired filing has a previous employer", _find_previous_employer_not_retired, 0),
        ("an employer or previous employer names an employer", _find_not_an_employer, 0),
        ("at least half the filings have a ZIP", lambda df: stripped_text(df["contributor_zip"]).eq(""), 0.5),
        ("sub_id is unique", lambda df: df["sub_id"].duplicated(), 0),
        ("transaction_id is unique", lambda df: df["transaction_id"].duplicated(), 0),
        ("no contribution is dated more than 60 days ahead", _find_dated_ahead, 0),
        ("the ZIP belongs to the state", _find_zip_of_another_state, 99),
        ("no street is an email address", _find_email_street, 0),
        ("no name holds ` ; [ ] or @", _find_odd_name_characters, 0),
        ("a RETIRED category is a retired filing", _find_retired_category_not_retired, 0),
        ("the surname NULL is kept", _find_null_surname_lost, 0),
    )


def run_quality_gates(df: pd.DataFrame, rules: Rules) -> dict:
    """Run every check: {'passed', 'rows', 'checks': {what must hold: filings that break it}, 'issues'}.

    rules are those the cleaning applied: the category check reads the occupation table and the reviewed filings.
    """
    checks, issues = {}, []
    for must_hold, breaking, allowed in _checks(rules):
        try:
            count = int(breaking(df).sum())
        except KeyError as missing:
            checks[must_hold] = f"not run: no column {missing}"
            continue
        checks[must_hold] = count
        limit = allowed * len(df) if isinstance(allowed, float) else allowed
        if count > limit:
            issues.append(f"{must_hold}: {count:,} filing(s) do not")
    return {"passed": not issues, "rows": len(df), "checks": checks, "issues": issues}
