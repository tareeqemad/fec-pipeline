"""Exact, externally verified address corrections (address_rules.csv).

A rule names one filing by match_sub_id, or else every filing whose street, state and ZIP (and unit, when given) read
so in standard form, before any rule is applied; it replaces the cells it fills, and [CLEAR] empties the street,
the unit or the ZIP. Rules do not read each other's results, so their order in the file does not matter, and two
rules that write one cell of one filing stop the run.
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
    """Read address_rules.csv; stop on a rule without its fields or one written twice."""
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


def _find_rule_filings(addresses: pd.DataFrame, rule: tuple, sub_ids: pd.Series) -> pd.Series:
    if rule.match_sub_id:
        return sub_ids.eq(rule.match_sub_id)
    mask = (
        addresses[FIXED["street"]].eq(rule.match_street)
        & addresses[FIXED["state"]].eq(rule.match_state)
        & addresses[FIXED["zip"]].eq(rule.match_zip)
    )
    if rule.match_unit:
        mask &= addresses[FIXED["unit"]].eq(rule.match_unit)
    return mask


def _describe(rule: tuple) -> str:
    return f"{rule.match_street} | {rule.match_state} | {rule.match_zip} | {rule.match_sub_id}"


def apply_address_rules(df: pd.DataFrame, rules: pd.DataFrame) -> None:
    """Apply each rule (read_address_rules) to the filings it names, as they read before any rule."""
    df[FIXED["unit"]] = df[FIXED["unit"]].astype(object)
    sub_ids = stripped_text(df["sub_id"])
    before = df[list(FIXED.values())].fillna("").astype(str)
    written = pd.DataFrame(False, index=df.index, columns=list(FIXED.values()))
    unused, moved, idle = [], [], []
    for row_number, rule in zip(rules.index + 2, rules.itertuples(index=False), strict=True):
        mask = _find_rule_filings(before, rule, sub_ids)
        if not mask.any():
            unused.append(_describe(rule))
            continue
        if rule.match_sub_id and not before.loc[mask, FIXED["street"]].eq(rule.match_street).all():
            moved.append(_describe(rule))  # the filing no longer reads as the rule says it was filed
        changes_a_cell = False
        for field, column in FIXED.items():
            value = getattr(rule, field)
            if not value:
                continue
            if (mask & written[column]).any():
                raise ValueError(f"Address rule on row {row_number} writes {column} of a filing another rule writes")
            written.loc[mask, column] = True
            new = "" if value == CLEAR else value
            changes_a_cell = changes_a_cell or before.loc[mask, column].ne(new).any()
            df.loc[mask, column] = pd.NA if value == CLEAR else value
        if not changes_a_cell:
            idle.append(_describe(rule))
    # A rule that matches nothing, or changes nothing, is mistyped or no longer needed.
    for message, rows in (
        ("%s address rules matched no filing: %s", unused),
        ("%s address rules name a filing whose street now reads otherwise: %s", moved),
        ("%s address rules change no cell: %s", idle),
    ):
        if rows:
            logger.warning("WARNING: " + message, len(rows), "; ".join(rows[:5]))
