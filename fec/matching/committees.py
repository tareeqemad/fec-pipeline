"""Resolve committee roles independently for each receipt."""

import re
from dataclasses import dataclass
from functools import cache
from typing import Any

import pandas as pd

from fec.shared import files, paths, receipts, rules


# Cycle-specific registry and independently reviewed filing decisions.
@dataclass(frozen=True)
class CommitteeRules:
    history: dict[tuple[str, str], dict]
    decisions: dict[tuple[str, str], dict]


# Reject duplicate cycles and reused evidence.
def read_committees(rows: list[dict]) -> CommitteeRules:
    history = {}
    for row in files.read_rows(paths.COMMITTEE_HISTORY):
        key = row["committee_id"], row["election_cycle"]
        if key in history or not re.fullmatch(r"C\d{8}", key[0]) or not key[1].isdigit():
            raise ValueError(f"Duplicate or invalid committee cycle: {key}")
        if not row["first_filing"] or row["first_filing"] > row["last_filing"] or not row["known_names"]:
            raise ValueError(f"Incomplete committee history: {key}")
        history[key] = row
    decisions = {(row["sub_id"], row["action"]): row for row in rows}
    if len(decisions) != len(rows) or any(not row["evidence_id"].isdigit() for row in rows):
        raise ValueError("Missing evidence or duplicate committee decision")
    if len({row["evidence_id"] for row in rows}) != len(rows):
        raise ValueError("A committee filing cannot serve as evidence twice")
    return CommitteeRules(history, decisions)


# Match punctuation variants only within a known committee.
@cache
def _spelling(name: str) -> str:
    return re.sub("[^A-Z0-9]", "", name.upper()).removesuffix("INC")


# Check only aliases of this particular registered ID.
def _known_name(entry: dict, name: str) -> bool:
    spelling = _spelling(name)
    return bool(spelling) and any(spelling == _spelling(alias) for alias in entry["known_names"].split("|"))


# Reject unknown cycles and dates outside the filing history.
def _active(registry: CommitteeRules, number: str, cycle: str, day: str) -> dict | None:
    row = registry.history.get((number, cycle))
    if row and row["first_filing"] <= day <= row["last_filing"]:
        return row
    return None


# Stop stale reviews from changing another receipt.
def _review(registry: CommitteeRules, row: Any, role: str, reported: str, day: str) -> tuple[str, str]:
    decision = registry.decisions.get((row.sub_id, role))
    if not decision:
        return "", ""
    if not rules.matches_committee_review(decision, row, row.committee_id, reported) or not _active(
        registry, decision["committee_id"], str(row.two_year_transaction_period), day
    ):
        raise ValueError(f"Stale committee review for {row.sub_id}")
    return decision["committee_id"], decision["evidence_id"]


# Keep contradictory or incomplete earmarks out of campaign totals.
def _destination(registry: CommitteeRules, row: Any, number: str, name: str, day: str) -> tuple[str, str, str]:
    reviewed, evidence = _review(registry, row, "destination", number, day)
    if reviewed:
        return reviewed, "verified", evidence
    if not number:
        status = "held" if receipts.mentions_earmark(row.fec_receipt_text) else "none"
        return "", status, ""
    entry = _active(registry, number, str(row.two_year_transaction_period), day)
    if not entry:
        return "", "held", ""
    if row.entity_type != "COMMITTEE/PAC" and row.fec_contributor_id not in ("", number):
        return "", "held", ""
    if not name and row.fec_contributor_id != number:
        return "", "held", ""
    if name and not _known_name(entry, name):
        return "", "held", ""
    return number, "reported", ""


# Require a payer ID independent of the beneficiary.
def _payer(registry: CommitteeRules, row: Any, reported: str, destination: str, day: str) -> tuple[str, str]:
    reviewed, evidence = _review(registry, row, "payer", reported, day)
    if row.entity_type != "COMMITTEE/PAC":
        if reviewed:
            raise ValueError(f"Non-committee payer review for {row.sub_id}")
        return "", ""
    number = reviewed or row.fec_contributor_id
    entry = _active(registry, number, str(row.two_year_transaction_period), day)
    if (
        not entry
        or number in (reported, destination)
        or not entry["payer_name"]
        or (row.contributor_name != entry["payer_name"] and not _known_name(entry, row.contributor_name))
    ):
        if reviewed:
            raise ValueError(f"Conflicting payer review for {row.sub_id}")
        return "", ""
    return number, evidence


# Preserve the filed target alongside the resolved target.
def resolve_committees(df: pd.DataFrame, registry: CommitteeRules) -> None:
    values = []
    payer_names = []
    for row in df.itertuples(index=False):
        day = str(row.contribution_receipt_date)[:10]
        reported, name = receipts.read_earmark(row.fec_receipt_text)
        destination, status, proof = _destination(registry, row, reported, name, day)
        payer, payer_proof = _payer(registry, row, reported, destination, day)
        values.append((reported, destination, status, proof, payer, payer_proof))
        entry = registry.history.get((payer, str(row.two_year_transaction_period)))
        payer_names.append(entry["payer_name"] if entry else "")
    columns = [
        "reported_committee_id",
        "earmarked_committee_id",
        "resolution_status",
        "destination_evidence_id",
        "contributor_committee_id",
        "payer_evidence_id",
    ]
    df[columns] = pd.DataFrame(values, columns=columns, index=df.index)
    canonical = pd.Series(payer_names, index=df.index)
    known = canonical.ne("")
    for column in ("contributor_name", "contributor_last_name"):
        df.loc[known, column] = canonical[known]
