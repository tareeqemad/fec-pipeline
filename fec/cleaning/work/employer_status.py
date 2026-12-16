"""A filing's work status."""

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
