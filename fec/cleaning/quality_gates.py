"""Checks the cleaned data must pass before it is saved or loaded; each returns the filings that break it.

clean.py runs them before it writes the cleaned file, loader.py again before it touches the database. A check
needing a column the file does not hold fails. Last, every sub_id a rule of data/rules names must be a filing:
a rule whose filing the FEC replaced or dropped stops the run with its file and line.
"""

import csv
from pathlib import Path

import pandas as pd

from fec.cleaning.addresses.standard_form import zip_place
from fec.cleaning.work.employer_status import is_real_employer
from fec.common.columns import RULE_SUB_ID_COLUMNS
from fec.common.committees import read_committees
from fec.common.settings import RULES_DIR
from fec.common.text import stripped_text
from fec.rules import Rules
from fec.vocabulary.tables import words
from fec.vocabulary.work_words import VALID_CATEGORIES

IDENTITY_STATUSES = ("confirmed", "held")


def _find_people(df: pd.DataFrame) -> pd.Series:
    return df["entity_type"].eq("INDIVIDUAL")


def _find_nan_text(df: pd.DataFrame) -> pd.Series:
    columns = [f"contributor_{name}" for name in ("occupation", "employer", "name", "city", "state", "street_1")]
    return pd.concat([df[column].astype("string").str.upper().eq("NAN") for column in columns], axis=1).any(axis=1)


def _find_unreadable_amount(df: pd.DataFrame) -> pd.Series:
    return pd.to_numeric(df["contribution_receipt_amount"], errors="coerce").isna()


def _find_unknown_category(df: pd.DataFrame) -> pd.Series:
    return ~stripped_text(df["occupation_category"]).isin(VALID_CATEGORIES)


def _find_category_not_the_table(df: pd.DataFrame, rules: Rules) -> pd.Series:
    # Read from the reviewed files alone: a filing with a reviewed category has it; an occupation of the category
    # table has the table's category, an empty one NO OCCUPATION. A field-less occupation (BROKER) may take the
    # field of the donor's other filings, and a text not in the table its last word's: neither is checked here.
    reviewed = rules.filing_corrections["occupation_category"]
    reviewed = stripped_text(df["sub_id"]).map(reviewed[reviewed.ne("")])
    occupation = stripped_text(df["contributor_occupation"])
    from_table = occupation.map(rules.work.categories).where(occupation.ne(""), "NO OCCUPATION")
    from_table = from_table.where(~occupation.isin(words("fieldless_occupations")))
    expected = reviewed.fillna(from_table)
    category = stripped_text(df["occupation_category"])
    return _find_people(df) & expected.notna() & category.ne(expected)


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


def _find_unreadable_date(df: pd.DataFrame) -> pd.Series:
    return pd.to_datetime(df["contribution_receipt_date"], errors="coerce").isna()


def _find_unknown_identity_status(df: pd.DataFrame) -> pd.Series:
    return ~stripped_text(df["identity_status"]).isin(IDENTITY_STATUSES)


def _find_unknown_committee(df: pd.DataFrame) -> pd.Series:
    known = {committee["committee_short"] for committee in read_committees() if committee["committee_short"]}
    return ~stripped_text(df["recipient_committee"]).isin(known)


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
        ("the occupation category is the reviewed one", lambda df: _find_category_not_the_table(df, rules), 0),
        (
            "the employer box names a company only on an active or self-employed filing",
            _find_company_beside_another_status,
            0,
        ),
        ("an active filing names its company", _find_active_without_company, 0),
        ("only a retired filing has a previous employer", _find_previous_employer_not_retired, 0),
        ("an employer or previous employer names an employer", _find_not_an_employer, 0),
        ("sub_id is a number", lambda df: ~stripped_text(df["sub_id"]).str.fullmatch(r"\d+"), 0),
        ("sub_id is unique", lambda df: df["sub_id"].duplicated(), 0),
        ("transaction_id is unique", lambda df: df["transaction_id"].duplicated(), 0),
        ("every contribution has a readable date", _find_unreadable_date, 0),
        ("no contribution is dated more than 60 days ahead", _find_dated_ahead, 0),
        (
            "every two-year period is a number",
            lambda df: pd.to_numeric(df["two_year_transaction_period"], errors="coerce").isna(),
            0,
        ),
        ("every filing has a donor key", lambda df: stripped_text(df["donor_key"]).eq(""), 0),
        ("the identity status is confirmed or held", _find_unknown_identity_status, 0),
        ("the recipient is a committee of data/reference/committees.csv", _find_unknown_committee, 0),
        ("the ZIP belongs to the state", _find_zip_of_another_state, 0),
        ("no street is an email address", _find_email_street, 0),
        ("no name holds ` ; [ ] or @", _find_odd_name_characters, 0),
        ("a RETIRED category is a retired filing", _find_retired_category_not_retired, 0),
        ("the surname NULL is kept", _find_null_surname_lost, 0),
    )


def rule_rows_naming_no_filing(sub_ids: pd.Series, rules_dir: Path = RULES_DIR) -> list[str]:
    """Return the place of each rule row whose sub_id (a column of RULE_SUB_ID_COLUMNS) names none of these filings."""
    filed = set(stripped_text(sub_ids))
    places = []
    for path in sorted(rules_dir.glob("*.csv")):
        with open(path, encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                for column, value in row.items():
                    if column in RULE_SUB_ID_COLUMNS and value.strip() and value.strip() not in filed:
                        places.append(f"{path.name} line {reader.line_num}: {column} {value.strip()}")
    return places


def run_quality_gates(df: pd.DataFrame, rules: Rules, rules_dir: Path = RULES_DIR) -> dict:
    """Run every check: {'passed', 'rows', 'checks': {what must hold: filings that break it}, 'issues'}.

    rules are those the cleaning applied: the category check reads the occupation table and the reviewed filings.
    rules_dir is the folder whose sub_ids must all be filings.
    """
    checks, issues = {}, []
    for must_hold, breaking, allowed in _checks(rules):
        try:
            count = int(breaking(df).sum())
        except KeyError as missing:
            checks[must_hold] = f"failed: no column {missing}"
            issues.append(f"{must_hold}: the file has no column {missing}")
            continue
        checks[must_hold] = count
        if count > allowed:
            issues.append(f"{must_hold}: {count:,} filing(s) do not")
    gone = rule_rows_naming_no_filing(df["sub_id"], rules_dir)
    checks["every sub_id a rule names is a filing"] = len(gone)
    issues += [f"a rule names a sub_id that is not a filing, {place}" for place in gone]
    return {"passed": not issues, "rows": len(df), "checks": checks, "issues": issues}
