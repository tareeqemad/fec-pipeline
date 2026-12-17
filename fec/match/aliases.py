"""Corroborate alternate first names using independent recipient filings."""

import csv
import re
from collections import Counter, defaultdict
from decimal import Decimal

import pandas as pd

from fec import paths
from fec.match import proof


def _text(value: str) -> str:
    """Ignore punctuation but retain every letter and digit."""
    return re.sub("[^A-Z0-9]", "", (value or "").upper())


def _site(row: dict) -> tuple:
    """Compare filed street, unit, state and postal district."""
    street = _text(row["contributor_street_1"])
    unit = _text(row["contributor_street_2"])
    state = _text(row["contributor_state"])
    postal = _text(row["contributor_zip"])
    if not state or not re.fullmatch(r"\d{5}(?:\d{4})?", postal):
        return ()
    if not re.search("[0-9]", street) or not re.search("[A-Z]", street) or "@" in row["contributor_street_1"]:
        return ()
    return street, unit, state, postal[:5]


def _work(row: dict) -> str:
    """Discard generic employment descriptions."""
    firm = _text(row["contributor_employer"])
    if len(firm) < 3 or firm.startswith(
        ("SELF", "RETIRED", "NOTEMPLOYED", "NONE", "UNKNOWN", "INFORMATION", "UNEMPLOYED")
    ):
        return ""
    return firm


def _signature(row: dict, committee: str) -> tuple:
    """Identify one transfer without relying on the donor name."""
    return (
        committee,
        str(row["contribution_receipt_date"])[:10],
        Decimal(str(row["contribution_receipt_amount"])),
        _site(row),
    )


def _compatible(rows: list[dict], left: str, right: str) -> bool:
    """Reject competing names, generations and contradictory middle names."""
    names = {proof.read_filed_name(row["contributor_name"]) for row in rows}
    if {n.first for n in names} != {left, right} or len({n.last for n in names}) != 1:
        return False
    if any(set(re.findall("[A-Z0-9]+", row["contributor_name"].upper())) & proof.GENERATION_SUFFIXES for row in rows):
        return False
    middles = {n.middle.strip(".") for n in names if n.middle}
    return len({m[:1] for m in middles}) <= 1 and len({m for m in middles if len(m) > 1}) <= 1


def _facts(row: dict) -> tuple:
    """Require a complete address and specific work together."""
    job = _text(row["contributor_occupation"])
    postal = _text(row["contributor_zip"])
    site = _site(row)
    if not site or len(postal) != 9 or not _work(row) or job in {"", "NA", "NONE", "RETIRED", "UNKNOWN", "NOTEMPLOYED"}:
        return ()
    return site, postal, _work(row), job


def _index(raw: dict, owners: dict, recipients: list[dict]) -> tuple:
    """Index source receipts and candidate identities before matching."""
    received = defaultdict(dict)
    for r in recipients:
        if r["entity_type"] == "IND" and r["receipt_type"] == "15E":
            received[_signature(r, r["committee_id"])][str(r["sub_id"])] = r
    sources = defaultdict(list)
    members = defaultdict(list)
    by_name = defaultdict(set)
    for sid, row in raw.items():
        destination = row["fec_contributor_id"]
        if destination and row["committee_id"] == "C00797670":
            sig = _signature(row, destination)
            if sig in received:
                sources[sig].append(sid)
        if sid in owners:
            members[owners[sid]].append(row)
            by_name[_text(row["contributor_name"]), _site(row)].add(owners[sid])
    return received, sources, members, by_name


def _target(source: dict, r: dict, targets: set, owner: str) -> bool:
    """Verify one unambiguous alternate name and employer."""
    if source["fec_entity_type"] != "IND":
        return False
    postals = {_text(row["contributor_zip"]) for row in (source, r)}
    if len({z for z in postals if len(z) == 9}) > 1:
        return False
    x, y = (proof.read_filed_name(row["contributor_name"]) for row in (source, r))
    if len(targets) != 1 or owner in targets or x.last != y.last or x.first == y.first:
        return False
    if not proof.share_a_full_name(x.first, y.first) or not proof.may_first_names_match(x.key, y.key):
        return False
    return bool(_work(source)) and _work(source) == _work(r)


def _collect(raw: dict, owners: dict, received: dict, sources: dict, by_name: dict) -> dict:
    """Collect unique matches before checking competing candidates."""
    links = defaultdict(list)
    for sig, ids in sources.items():
        if len(ids) != 1 or len(received[sig]) != 1 or not sig[-1] or sig[2] <= 0:
            continue
        sid = ids[0]
        if sid not in owners:
            continue
        r = next(iter(received[sig].values()))
        targets = by_name[_text(r["contributor_name"]), sig[-1]]
        if not _target(raw[sid], r, targets, owners[sid]):
            continue
        a, b = sorted((owners[sid], next(iter(targets))))
        links[a, b].append((sid, r))
    return links


def find_links(raw: dict, owners: dict, recipients: list[dict]) -> dict:
    """Find unique independently corroborated nickname pairs."""
    received, sources, members, by_name = _index(raw, owners, recipients)
    links = _collect(raw, owners, received, sources, by_name)
    degree = Counter(k for pair in links for k in pair)
    results = {}
    for (a, b), matches in links.items():
        if degree[a] != 1 or degree[b] != 1 or len({r["committee_id"] for _, r in matches}) < 2:
            continue
        left, right = members[a], members[b]
        if len({str(r["contribution_receipt_date"])[:10] for _, r in matches}) < 2:
            continue
        if {row["contribution_receipt_date"] for row in left} & {row["contribution_receipt_date"] for row in right}:
            continue
        sid, r = matches[0]
        x, y = (proof.read_filed_name(row["contributor_name"]) for row in (raw[sid], r))
        if not _compatible(left + right + [row for _, row in matches], x.first, y.first):
            continue
        shared = set(map(_facts, left)) & set(map(_facts, right)) - {()}
        if shared and any(_facts(raw[i]) in shared for i, _ in matches):
            results[a, b] = matches
    return results


def validate(raw: pd.DataFrame | None, owners: dict, active: list) -> None:
    """Recheck approved pairs against the original uncorrected filings."""
    if raw is None:
        raise ValueError("Recipient matches require raw filings")
    with paths.ALIAS_RECEIPTS.open(encoding="utf-8") as stream:
        recipients = list(csv.DictReader(stream))
    rows = {str(r["sub_id"]): r for r in raw.astype(object).where(raw.notna(), None).to_dict("records")}
    links = find_links(rows, owners, recipients)
    for a, b, _, _ in active:
        if tuple(sorted((owners[a], owners[b]))) not in links:
            raise ValueError(f"Insufficient recipient evidence for {a} and {b}")
