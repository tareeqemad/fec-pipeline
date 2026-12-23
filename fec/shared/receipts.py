"""What each FEC receipt is, and its earmark."""

import re

import pandas as pd

from fec.shared import text_tools

CONTRIBUTION = "contribution"
MEMO = "memo entry"
OFFSET = "offset or fee"
REFUND = "refund"
OTHER_INCOME = "other income"

# The receipt lines of FEC Form 3X that carry filings.
KIND_OF_LINE = {
    "11A": CONTRIBUTION,
    "11AI": CONTRIBUTION,
    "11AII": CONTRIBUTION,
    "11B": CONTRIBUTION,
    "11C": CONTRIBUTION,
    "15": OFFSET,
    "16": REFUND,
    "17": OTHER_INCOME,
}
# Line 17 also holds gifts to a second account.
_SECOND_ACCOUNT = "NON-CONTRIBUTION ACCOUNT"
_NOT_A_GIFT_RE = re.compile(r"(?<!SEE )REFUND|INVESTMENT GAIN")
_EARMARK_RE = re.compile(r"^(?:EARMARK(?:ED)? FOR )+(.*?)\s*\((C\d{8})\)")


# Name what each filing is; stop on an unknown line.
def name_kinds(raw: pd.DataFrame) -> pd.Series:
    lines, notes = text_tools.fill_text(raw["fec_line_number"]), text_tools.fill_text(raw["fec_memo_text"])
    kinds = lines.map(KIND_OF_LINE)
    if kinds.isna().any():
        unknown = raw.loc[kinds.isna(), "sub_id"]
        raise ValueError(
            f"{len(unknown):,} filing(s) are on a line of the FEC form the pipeline does not know "
            f"({', '.join(sorted(set(lines[unknown.index])))}), the first {unknown.iloc[0]}: add it to KIND_OF_LINE"
        )
    second_account = notes.str.contains(_SECOND_ACCOUNT, regex=False) & ~notes.str.contains(_NOT_A_GIFT_RE)
    kinds = kinds.mask(lines.eq("17") & second_account, CONTRIBUTION)
    return kinds.mask(text_tools.fill_text(raw["fec_memo_code"]).eq("X"), MEMO)


# Return the committee an earmarked gift goes to: ID, name.
def read_earmark(text: str) -> tuple[str, str]:
    found = _EARMARK_RE.match(text or "")
    return (found[2], found[1]) if found else ("", "")
