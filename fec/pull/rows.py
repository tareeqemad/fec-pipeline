"""Turn one FEC API result into one row of contributions.csv."""

from decimal import Decimal, InvalidOperation

RAW_FIELDS = [
    "sub_id",
    "transaction_id",
    "two_year_transaction_period",
    "committee_id",
    "contributor_name",
    "contributor_first_name",
    "contributor_last_name",
    "contributor_street_1",
    "contributor_street_2",
    "contributor_city",
    "contributor_state",
    "contributor_zip",
    "contributor_employer",
    "contributor_occupation",
    "is_individual",
    "contribution_receipt_date",
    "contribution_receipt_amount",
]

# FEC fields saved under a column name of their own, after the filed ones: the column, and the API field it holds.
# Filings pulled before 2026-09 have them empty.
SOURCE_FIELDS = {
    "fec_entity_type": "entity_type",
    "fec_contributor_id": "contributor_id",
    # the filing page: https://docquery.fec.gov/cgi-bin/fecimg/?<image_number>
    "fec_image_number": "image_number",
}

# The fields asked of the API.
FIELDS = RAW_FIELDS + list(SOURCE_FIELDS.values())

# The columns of contributions.csv.
COLUMNS = RAW_FIELDS + list(SOURCE_FIELDS)


def _read_amount(value: object, sub_id: str) -> Decimal:
    try:
        amount = Decimal(str(value).strip())
    except InvalidOperation:
        amount = Decimal("NaN")
    if not amount.is_finite():
        raise ValueError(f"Invalid contribution_receipt_amount for sub_id {sub_id}: {value!r}")
    return amount


def build_row(sub_id: str, result: dict) -> list:
    """Build the raw CSV row of one filing: date without time, a checked amount, and the FEC's source fields."""
    values = {field: result.get(field) for field in RAW_FIELDS}
    values["sub_id"] = sub_id
    filed_date = str(result.get("contribution_receipt_date") or "")
    values["contribution_receipt_date"] = filed_date[:10] if filed_date.strip() else None
    values["contribution_receipt_amount"] = _read_amount(result.get("contribution_receipt_amount"), sub_id)
    for column, field in SOURCE_FIELDS.items():
        values[column] = str(result.get(field) or "").strip().upper()
    return [values[column] for column in COLUMNS]
