"""Exact, externally verified address corrections (address_rules.csv).

A rule matches a filed street, state and ZIP, optionally one unit or one filing, and replaces the cells it fills;
[CLEAR] empties the street, the unit or the ZIP.
"""

from pathlib import Path

import pandas as pd

from fec.common.files import CLEAR
from fec.common.log import get_logger
from fec.common.settings import ADDRESS_RULES_CSV
from fec.common.text import stripped_text

logger = get_logger(__name__)

MATCH = ("match_street", "match_state", "match_zip", "match_unit", "match_sub_id")
FIXED = {
    "street": "contributor_street_1",
    "unit": "contributor_street_2",
    "city": "contributor_city",
    "state": "contributor_state",
    "zip": "contributor_zip",
}


def read_address_rules(path: Path = ADDRESS_RULES_CSV) -> pd.DataFrame:
    """Read address_rules.csv, in file order; stop on a rule without its fields or one written twice."""
    rules = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    for column in rules.columns:
        rules[column] = rules[column].str.strip()
        if column in MATCH[:4]:
            rules[column] = rules[column].str.upper()
    invalid = (
        rules[["match_street", "match_state", "street", "source"]].eq("").any(axis=1)
        | (rules["unit"].eq(CLEAR) & rules["match_unit"].eq(""))
        | rules.duplicated(list(MATCH))
    )
    if invalid.any():
        csv_rows = [row + 2 for row in rules.index[invalid]]
        raise ValueError(f"Invalid or duplicate address rule on row(s) {csv_rows}")
    return rules


def _find_rule_filings(df: pd.DataFrame, rule: tuple, sub_ids: pd.Series) -> pd.Series:
    mask = (
        df[FIXED["street"]].fillna("").eq(rule.match_street)
        & df[FIXED["state"]].fillna("").eq(rule.match_state)
        & df[FIXED["zip"]].fillna("").eq(rule.match_zip)
    )
    if rule.match_unit:
        mask &= df[FIXED["unit"]].fillna("").eq(rule.match_unit)
    if rule.match_sub_id:
        mask &= sub_ids.eq(rule.match_sub_id)
    return mask


def apply_address_rules(df: pd.DataFrame, rules: pd.DataFrame) -> int:
    """Apply the rules (read_address_rules) in file order and return the filings changed."""
    columns = list(FIXED.values())
    df[FIXED["unit"]] = df[FIXED["unit"]].astype(object)
    before = df[columns].fillna("")
    sub_ids = stripped_text(df["sub_id"])
    unused = []
    for rule in rules.itertuples(index=False):
        mask = _find_rule_filings(df, rule, sub_ids)
        if not mask.any():
            unused.append(f"{rule.match_street} | {rule.match_state} | {rule.match_zip}")
        for field, column in FIXED.items():
            value = getattr(rule, field)
            if value:
                df.loc[mask, column] = pd.NA if value == CLEAR else value
    # A rule that matches nothing is mistyped or no longer needed.
    if unused:
        logger.warning("WARNING: %s address rules matched no filing: %s", len(unused), "; ".join(unused[:5]))
    return int(df[columns].fillna("").ne(before).any(axis=1).sum())
