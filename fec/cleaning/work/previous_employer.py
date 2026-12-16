"""Each filing's employer status, and the previous employer on each retired filing, as of that filing.

read_work leaves in contributor_employer the company each filing names, whatever its status, so that matching
reads it as proof. Once donors are known, resolve_employers writes the status and moves the company where it
belongs: a working filing keeps it, a retired filing names it as its previous employer, a filing of a donor with no
work names none. Every retired filing of a person takes, in this order:
1. the reviewed answer for the donor (the previous_employer of a row of data/rules/filing_corrections.csv, read from
   their filings to other committees), on all the donor's retired filings; [CLEAR] means none;
2. the company the retired filing itself names (RETIRED FROM ACME, or ACME beside RETIRED);
3. else the company named by the donor's most recent earlier filing, working or retired. Earlier means before this
   filing in the order (contribution_receipt_date, sub_id), so a tie on the date is settled the same way on every run.

A filing's value never depends on a later filing. A donor whose identity is not confirmed keeps only what their own
filing names.
"""

import numpy as np
import pandas as pd

from fec.cleaning.work.employer_status import WORKING, employer_statuses
from fec.cleaning.work.work_fields import WorkRules, read_box, tidy_box_text
from fec.common.files import CLEAR
from fec.common.log import get_logger
from fec.common.text import stripped_text

logger = get_logger(__name__)


def _reviewed_previous_employers(reviewed_rows: tuple[dict, ...], donors: dict, work: WorkRules) -> dict:
    found, missing = {}, []
    for row in reviewed_rows:
        value = row["previous_employer"]
        donor = donors.get(row["sub_id"])
        if not donor:
            missing.append(row["sub_id"])
        else:
            # The text the donor filed elsewhere, read as an employer box is.
            found[donor] = "" if value.upper() == CLEAR else read_box(tidy_box_text(value, True), True, work).company
    if missing:
        logger.warning("WARNING: %s previous employer rules found no filing: %s", len(missing), ", ".join(missing[:5]))
    return found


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
    # The company each filing names that counts for later ones: a working or a retired filing's.
    own = stripped_text(df["contributor_employer"]).where(people & status.isin([*WORKING, "retired"]), "")
    earlier = _company_named_earlier(df[people], own[people]).reindex(df.index, fill_value="")
    donor_of_filing = dict(zip(df["sub_id"].astype(str), df["donor_key"], strict=True))
    reviewed = _reviewed_previous_employers(reviewed_rows, donor_of_filing, work)

    result = pd.Series("", index=df.index, dtype=object)
    result[retired] = own.where(own.ne(""), earlier)[retired]
    has_review = retired & df["donor_key"].isin(reviewed.keys())
    result[has_review] = df.loc[has_review, "donor_key"].map(reviewed)
    # A donor whose identity is not confirmed keeps only what their own filing names.
    held = retired & df["identity_status"].ne("confirmed")
    result[held] = own[held]
    return result


def resolve_employers(df: pd.DataFrame, reviewed_rows: tuple[dict, ...], work: WorkRules) -> pd.DataFrame:
    """Set each filing's employer status, the previous employer of each retired filing, and the current employer.

    reviewed_rows are the rows of filing_corrections.csv that give a previous employer.
    """
    status = employer_statuses(df)
    df["employer_status"] = status
    df["previous_employer"] = previous_employers(df, status, reviewed_rows, work)
    df["contributor_employer"] = df["contributor_employer"].where(status.isin(WORKING), np.nan)
    return df
