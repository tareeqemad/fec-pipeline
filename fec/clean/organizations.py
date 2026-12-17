"""Review organization identities independently of employment and display corrections."""

import re
from dataclasses import replace

import pandas as pd

from fec import common, paths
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


def _approved_keys(raw: pd.DataFrame, evidence: pd.DataFrame) -> dict[str, str]:
    """Require complete groups and unchanged filing evidence."""
    fields = {
        "group",
        "sub_id",
        "transaction_id",
        "committee_id",
        "contributor_name",
        *common.ADDRESS_COLUMNS,
        "contribution_receipt_date",
        "contribution_receipt_amount",
        "fec_image_number",
    }
    if set(evidence.columns) != fields:
        raise ValueError("Unexpected organization evidence columns")
    if evidence.empty or evidence["sub_id"].duplicated().any() or evidence["group"].eq("").any():
        raise ValueError("Missing or duplicate organization approvals")
    approved = {}
    current = raw.loc[raw["sub_id"].isin(evidence["sub_id"])].set_index("sub_id")
    if not current.index.is_unique or not current["fec_entity_type"].eq("ORG").all():
        raise ValueError("Review duplicate or reclassified organization filings")
    for group, members in evidence.groupby("group"):
        sites = {_site(row) for row in members[list(common.ADDRESS_COLUMNS)].itertuples(index=False, name=None)}
        if (
            len(members) < 2
            or len(sites) != 1
            or len(members[["contributor_name", "committee_id"]].drop_duplicates()) != 1
            or not members["contributor_name"].iloc[0]
            or not all((site[0] and site[2] and site[3]) for site in sites)
        ):
            raise ValueError(f"Inconsistent organization evidence for {group}")
        expected = members.drop(columns="group").set_index("sub_id")
        if not expected.index.isin(current.index).all():
            continue
        filed = current.loc[expected.index].fillna("")
        if filed["fec_contributor_id"].ne("").any():
            continue
        amount = "contribution_receipt_amount"
        if not pd.to_numeric(filed[amount]).eq(pd.to_numeric(expected[amount])).all():
            continue
        fields = expected.columns.drop(amount)
        if filed[fields].eq(expected[fields]).all().all():
            approved.update(dict.fromkeys(expected.index, keys.build_group_key(f"ORG|{group}")))
    return approved


def check_approved(df: pd.DataFrame, approved: dict[str, str]) -> None:
    """Check exact membership, including accidental joins from unrelated receipts."""
    selected = df.loc[df["sub_id"].isin(approved) | df["donor_key"].isin(approved.values())]
    if (
        len(selected) != len(approved)
        or not selected["entity_type"].eq("ORGANIZATION").all()
        or not selected["identity_status"].eq("confirmed").all()
        or dict(zip(selected["sub_id"], selected["donor_key"], strict=True)) != approved
    ):
        raise ValueError("Reviewed organization membership changed")


def review(raw: pd.DataFrame, overrides: set[str]) -> pd.DataFrame:
    """List the receipts remaining on hold."""
    return resolve(raw, overrides)[0]


def resolve(raw: pd.DataFrame, overrides: set[str]) -> tuple[pd.DataFrame, dict[str, str]]:
    """Separate reviewed groups from uncertain organization receipts."""
    evidence = common.read_text_csv(paths.ORGANIZATION_RECEIPTS)
    approved = _approved_keys(raw, evidence)
    reserved = evidence["contributor_name"].map(normalize).str.replace(_LEGAL_END, "", regex=True)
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
    reasons.loc[stem.isin(reserved) | firms["sub_id"].isin(evidence["sub_id"])] = "outside reviewed organization group"
    reasons.loc[places.groupby(names).transform("nunique").gt(1)] = "different filed locations"
    reasons.loc[places.map(lambda site: not all((site[0], site[2], site[3])))] = "incomplete filed location"
    reasons.loc[names.groupby(compact).transform("nunique").gt(1)] = "ambiguous word spacing"
    reasons.loc[names.groupby(stem).transform("nunique").gt(1)] = "different legal forms"
    reasons.loc[names.eq("")] = "missing organization name"
    reasons.loc[firms["fec_entity_type"].ne("ORG")] = "source entity type conflict"
    pending = reasons.ne("") & ~firms["sub_id"].isin(approved)
    return firms.assign(reason=reasons).loc[pending], approved


def with_holds(identity: keys.IdentityRules, review_rows: pd.DataFrame) -> keys.IdentityRules:
    """Keep each uncertain organization receipt independent."""
    held = {sid: f"ORG|{sid}" for sid in review_rows["sub_id"]}
    return replace(identity, held_filings=identity.held_filings | held)
