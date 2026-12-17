"""Review organization identities independently of employment and display corrections."""

import re
from dataclasses import replace

import pandas as pd

from fec import common
from fec.clean import addresses
from fec.match import keys

_LEGAL_END = re.compile(r" (?:LLC|LLP|INC|INCORPORATED|LP|LTD|CORP|CORPORATION|PLLC|LIMITED)$")


def normalize(name: str) -> str:
    """Standardize punctuation while preserving filed legal forms."""
    text = common.uppercase_text(name).replace("&", " AND ").replace(",", " ")
    return " ".join(text.replace(".", "").split())


def _site(row: tuple) -> tuple[str, ...]:
    """Compare filed locations before display corrections or alignment."""
    street, unit, city, state, zipcode = row
    first, second = addresses.standardize_street(street, unit, city, state, zipcode, for_matching=True)
    return first, second, state, addresses.get_five_digit_zip(zipcode)


def review(raw: pd.DataFrame, overrides: set[str]) -> pd.DataFrame:
    """Identify receipts lacking consistent organization evidence."""
    selected = raw["fec_entity_type"].eq("ORG") | raw["sub_id"].isin(overrides)
    firms = raw.loc[selected, ["sub_id", "contributor_name", "fec_entity_type", "contribution_receipt_amount"]].copy()
    names = firms["contributor_name"].fillna("").map(normalize)
    sites = raw.loc[selected, list(common.ADDRESS_COLUMNS)].apply(common.uppercase_series)
    places = pd.Series(
        [_site(row) for row in sites.itertuples(index=False, name=None)], index=firms.index, dtype=object
    )
    stem = names.str.replace(_LEGAL_END, "", regex=True)
    compact = names.str.replace(" ", "", regex=False)
    reasons = pd.Series("", index=firms.index)
    reasons.loc[places.groupby(names).transform("nunique").gt(1)] = "different filed locations"
    reasons.loc[places.map(lambda site: not all((site[0], site[2], site[3])))] = "incomplete filed location"
    reasons.loc[names.groupby(compact).transform("nunique").gt(1)] = "ambiguous word spacing"
    reasons.loc[names.groupby(stem).transform("nunique").gt(1)] = "different legal forms"
    reasons.loc[names.eq("")] = "missing organization name"
    reasons.loc[firms["fec_entity_type"].ne("ORG")] = "source entity type conflict"
    return firms.assign(reason=reasons).loc[reasons.ne("")]


def with_holds(identity: keys.IdentityRules, review_rows: pd.DataFrame) -> keys.IdentityRules:
    """Keep each uncertain organization receipt independent."""
    held = {sid: f"ORG|{sid}" for sid in review_rows["sub_id"]}
    return replace(identity, held_filings=identity.held_filings | held)
