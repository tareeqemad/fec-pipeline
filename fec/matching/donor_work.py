"""Work fields that need the donor's other filings: settle_retired_employer, run by standardize_donors.

(then the reviewed filing corrections, fec/cleaning/filing_corrections.py)
"""

import numpy as np
import pandas as pd

from fec.cleaning.work.employer_status import is_real_employer
from fec.common.text import upper_text


def settle_retired_employer(df: pd.DataFrame) -> None:
    """Mark a retired filing's work status RETIRED; a company filed in its employer box becomes the previous one.

    It runs after matching on purpose: matching reads the company in a retired filing's employer box as proof. Run
    before matching (measured 2026-12-14), one donor splits, joined only by UNIVERSITY OF CONNECTICUT there.
    """
    retired_category = df["occupation_category"].eq("RETIRED")
    retired_occupation = upper_text(df["contributor_occupation"]).eq("RETIRED")
    said_retired = retired_category & retired_occupation
    # The filing said RETIRED beside a profession (RETIRED JUDGE MEDIATOR).
    said_retired |= df["_retired_marker"].fillna(False).astype(bool)
    retired = df["entity_type"].eq("INDIVIDUAL") & said_retired & df["_work_status"].ne("RETIRED")
    company = retired & upper_text(df["previous_employer"]).eq("") & df["contributor_employer"].map(is_real_employer)
    df.loc[company, "previous_employer"] = df.loc[company, "contributor_employer"]
    df.loc[retired, "contributor_employer"] = np.nan
    df.loc[retired, "_work_status"] = "RETIRED"
