"""A filing's work status, and the company it lets the filing work at now."""

import pandas as pd

from fec.common.text import stripped_text

# The work status read_work took from the boxes, and the employer_status it gives.
_STATUSES = {"RETIRED": "retired", "NOT EMPLOYED": "not_employed", "SELF-EMPLOYED": "self_employed"}
WORKING = ("active", "self_employed")


def employer_status(work_status: str, company: str) -> str:
    """Return retired, not_employed or self_employed as the boxes state it, else active with a company or missing."""
    return _STATUSES.get(work_status) or ("active" if company else "missing")


def employer_statuses(df: pd.DataFrame) -> pd.Series:
    """Return the employer status of every filing; a committee and an organisation are named for their type."""
    work = zip(stripped_text(df["_work_status"]), stripped_text(df["contributor_employer"]), strict=True)
    status = pd.Series([employer_status(*each) for each in work], index=df.index, dtype=object)
    status[df["entity_type"].eq("COMMITTEE/PAC")] = "committee"
    status[df["entity_type"].eq("ORGANIZATION")] = "organization"
    return status


def current_employer_name(status: object, employer: object) -> str:
    """Return the company a filing works at now: its employer, when the status is a working one."""
    if status not in WORKING or not isinstance(employer, str):
        return ""
    return employer.strip()


def referenced_employers(df: pd.DataFrame) -> set[str]:
    """Return the companies the database must hold: current employers, and the previous ones of retired filings."""
    rows = df[df["entity_type"].eq("INDIVIDUAL")]
    work = rows[["employer_status", "contributor_employer"]].itertuples(index=False)
    names = {current_employer_name(status, employer) for status, employer in work}
    names |= set(stripped_text(rows.loc[rows["employer_status"].eq("retired"), "previous_employer"]))
    return names - {""}
