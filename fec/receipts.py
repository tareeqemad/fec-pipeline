"""Keep OpenFEC codes separate from analytical receipt categories."""

import pandas as pd

from fec import common, paths

FIELDS = (
    "filing_form",
    "line_number",
    "line_number_label",
    "receipt_type",
    "receipt_type_desc",
    "memo_code",
    "memoed_subtotal",
)
COLUMNS = ["sub_id", *FIELDS]

# F3X Schedule A itemized receipts.
F3X_LINES = {
    "11AI": "contribution",
    "11B": "contribution",
    "11C": "contribution",
    "15": "expense_offset",
    "16": "refund",
    "17": "other_receipt",
}


def classify(df: pd.DataFrame) -> pd.Series:
    """Classify F3X receipts without changing any source fields."""
    missing = set(FIELDS).difference(df.columns)
    if missing:
        raise ValueError(f"Missing OpenFEC receipt fields: {sorted(missing)}")
    form = df["filing_form"].fillna("")
    code = df["memo_code"].fillna("")
    subtotal = df["memoed_subtotal"].fillna("").astype(str).str.lower()
    known = form.eq("F3X") & code.eq("") & subtotal.isin(["", "false"])
    category = df["line_number"].map(F3X_LINES).where(known).fillna("unclassified")
    return category.mask(code.eq("X") | subtotal.eq("true"), "memo")


def for_filings(filings: pd.DataFrame) -> pd.DataFrame:
    """Align OpenFEC metadata by receipt ID, rejecting incomplete snapshots."""
    types = common.read_text_csv(paths.RECEIPT_TYPES).set_index("sub_id")
    if not types.index.is_unique:
        raise ValueError("Receipt metadata contains duplicate sub_ids")
    ids = pd.Index(filings["sub_id"].astype(str))
    if not ids.is_unique or not ids.sort_values().equals(types.index.sort_values()):
        raise ValueError("Receipt classification sub_ids differ from filings")
    aligned = types.loc[ids].set_axis(filings.index)
    aligned["receipt_category"] = classify(aligned)
    return aligned
