"""Each filing's employer status, and the previous employer on each retired filing, as of that filing.

Every retired filing of a person takes, in this order:
1. the reviewed answer for the donor (data/rules/previous_employers.csv, read from their filings to other
   committees), on all the donor's retired filings; [CLEAR] means none;
2. the company the retired filing itself names (RETIRED FROM ACME);
3. else the company named by the donor's most recent earlier filing: the employer of a working filing (active
   or self-employed), or the company an earlier retired filing names. Earlier means before this filing in the
   order (contribution_receipt_date, sub_id), so a tie on the date is settled the same way on every run.

A filing's value never depends on a later filing. A filing that names no company (NOT EMPLOYED, a blank
employer) passes the last named company on. A donor whose identity is not confirmed keeps only what their own
filing names. Only retired filings carry a previous employer.
"""

from pathlib import Path

import numpy as np
import pandas as pd

from fec.cleaning.work.company_evidence import WorkRules
from fec.cleaning.work.employer_status import classify_employer_statuses, current_employer_name, is_real_employer
from fec.cleaning.work.work_fields import company_named
from fec.common.files import CLEAR
from fec.common.log import get_logger
from fec.common.settings import PREVIOUS_EMPLOYERS_CSV
from fec.vocabulary.tables import read_rows

logger = get_logger(__name__)


def read_previous_employers(path: Path = PREVIOUS_EMPLOYERS_CSV) -> tuple[dict, ...]:
    """Read previous_employers.csv: a filing's sub_id and the reviewed previous employer of its donor."""
    return tuple(read_rows(path))


def _reviewed_previous_employers(reviewed_rows: tuple[dict, ...], donors: dict, work: WorkRules) -> dict:
    found, missing = {}, []
    for row in reviewed_rows:
        value = (row.get("previous_employer") or "").strip()
        donor = donors.get(row["sub_id"].strip())
        if not donor:
            missing.append(row["sub_id"])
        elif value:
            found[donor] = "" if value.upper() == CLEAR else company_named(value, work)
    if missing:
        logger.warning(
            "WARNING: %s previous employer rules found no filing: %s",
            len(missing),
            ", ".join(missing[:5]),
        )
    return found


def _company_named_by_each_filing(df: pd.DataFrame, status: pd.Series) -> pd.Series:
    """Return the company each filing names: a working filing's employer, a retired filing's own company."""
    named = pd.Series("", index=df.index, dtype=object)
    # A self-employed filing counts when its employer box names a company (NJ MANAGEMENT CORP).
    working = status.isin(["active", "self_employed"])
    named[working] = _company_or_nothing(df.loc[working, "contributor_employer"])
    retired = status.eq("retired")
    named[retired] = _company_or_nothing(df.loc[retired, "previous_employer"])
    return named


def _company_or_nothing(texts: pd.Series) -> pd.Series:
    # The cleaned boxes were read once by read_work: a text that names a company stays as it is.
    return texts.map(lambda text: str(text).strip() if is_real_employer(text) else "")


def _company_named_earlier(df: pd.DataFrame, named: pd.Series) -> pd.Series:
    """Return, for each filing, the company named by the same donor's most recent earlier filing, or ''."""
    ordered = pd.DataFrame(
        {
            "donor_key": df["donor_key"],
            "date": df["contribution_receipt_date"],
            "sub_id": df["sub_id"].astype(str),
            "company": named.replace("", pd.NA),
        }
    ).sort_values(["date", "sub_id"])
    # The last company named up to and including each filing, then moved one filing down,
    # so that each filing sees only the filings before it.
    named_so_far = ordered.groupby("donor_key")["company"].ffill()
    named_before = named_so_far.groupby(ordered["donor_key"]).shift()
    return named_before.reindex(df.index).fillna("")


def previous_employers(
    df: pd.DataFrame, status: pd.Series, reviewed_rows: tuple[dict, ...], work: WorkRules
) -> pd.Series:
    """Return the previous employer on each retired filing of a person, as of that filing."""
    people = df["entity_type"].eq("INDIVIDUAL")
    retired = people & status.eq("retired")
    named = _company_named_by_each_filing(df[people], status[people])
    earlier = _company_named_earlier(df[people], named)
    own = named.reindex(df.index, fill_value="")
    own_or_earlier = own.where(own.ne(""), earlier.reindex(df.index, fill_value=""))
    donor_of_filing = dict(zip(df["sub_id"].astype(str), df["donor_key"], strict=True))
    reviewed = _reviewed_previous_employers(reviewed_rows, donor_of_filing, work)

    result = pd.Series("", index=df.index, dtype=object)
    result[retired] = own_or_earlier[retired]
    has_review = retired & df["donor_key"].isin(reviewed.keys())
    result[has_review] = df.loc[has_review, "donor_key"].map(reviewed)
    # A donor whose identity is not confirmed keeps only what their own filing names.
    held = retired & df["identity_status"].ne("confirmed")
    result[held] = own[held]
    return result


def resolve_employers(df: pd.DataFrame, reviewed_rows: tuple[dict, ...], work: WorkRules) -> pd.DataFrame:
    """Set each filing's employer status and the previous employer of each retired filing.

    reviewed_rows are the rows of previous_employers.csv (read_previous_employers). Then the employer box keeps the
    company alone: a status the filing gave there (RETIRED, SELF-EMPLOYED) is in employer_status, and a company the
    status does not let it work at now (a retired filing's) is not a current employer (2026-12-15).
    """
    status = classify_employer_statuses(df)
    status[df["entity_type"].eq("COMMITTEE/PAC")] = "committee"
    status[df["entity_type"].eq("ORGANIZATION")] = "organization"
    df["employer_status"] = status
    df["previous_employer"] = previous_employers(df, status, reviewed_rows, work)
    companies = [
        current_employer_name(each, employer) for each, employer in zip(status, df["contributor_employer"], strict=True)
    ]
    df["contributor_employer"] = pd.Series(companies, index=df.index, dtype=object).replace("", np.nan)
    return df
