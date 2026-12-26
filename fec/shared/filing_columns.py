"""The columns of the cleaned files, and reading them."""

import pandas as pd

from fec.shared import text_tools, word_lists

ADDRESS_COLUMNS = (
    "contributor_street_1",
    "contributor_street_2",
    "contributor_city",
    "contributor_state",
    "contributor_zip",
)
# Keep financial codes separate from committee assignments.
COMMITTEE_COLUMNS = (
    "fec_line_number",
    "fec_memo_code",
    "fec_contributor_id",
    "contributor_committee_id",
    "reported_committee_id",
    "resolution_status",
    "payer_evidence_id",
    "destination_evidence_id",
)
# The cleaned columns, in this order: what clean.py writes.
CLEANED_COLUMNS = (
    "sub_id",
    "transaction_id",
    "two_year_transaction_period",
    "recipient_committee",
    # who the donor is, from donor matching
    "donor_key",
    "entity_type",
    "contributor_first_name",
    "contributor_last_name",
    *ADDRESS_COLUMNS,
    "contributor_employer",
    "contributor_occupation",
    "occupation_category",
    "contribution_receipt_date",
    "contribution_receipt_amount",
    "previous_employer",
    "employer_status",
    # the campaign an earmarked gift is for
    "earmarked_committee_id",
    *COMMITTEE_COLUMNS,
)
POINT_COLUMNS = ("latitude", "longitude")
# What geocode.py writes: the map point after previous_employer.
_POINT_AT = CLEANED_COLUMNS.index("previous_employer") + 1
LOADED_COLUMNS = (*CLEANED_COLUMNS[:_POINT_AT], *POINT_COLUMNS, *CLEANED_COLUMNS[_POINT_AT:])
# An address as the database holds it.
ADDRESS_TABLE_COLUMNS = ("street_1", "street_2", "city", "state_code", "zip_code")
# What clean.py writes for each company office.
OFFICE_COLUMNS = ("employer_name", *ADDRESS_TABLE_COLUMNS, *POINT_COLUMNS)


# Mark the filings of people whose identity is confirmed.
def find_confirmed_people(df: pd.DataFrame) -> pd.Series:
    return df["entity_type"].eq("INDIVIDUAL") & df["identity_status"].eq("confirmed")


# Map each filing's sub_id to its donor key.
def map_donor_keys(filings: pd.DataFrame) -> dict[str, str]:
    return dict(zip(filings["sub_id"], filings["donor_key"], strict=True))


# Mark the filings whose state is ZZ.
def is_abroad(df: pd.DataFrame) -> pd.Series:
    return text_tools.uppercase_series(df["contributor_state"]).eq(word_lists.ABROAD_STATE_CODE)


# Return the companies the filings name.
def get_employer_names(df: pd.DataFrame) -> list[str]:
    return sorted((set(df["contributor_employer"]) | set(df["previous_employer"])) - {""})
