"""Compare recipient filings without adding them to contributions."""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from datetime import date
from itertools import combinations, pairwise

import pandas as pd

from fec import common, paths
from fec.clean import addresses
from fec.match import aliases, proof

CONDUIT = "C00797670"
FIELDS = [
    "reason",
    "donor_key_a",
    "donor_key_b",
    "sub_id_a",
    "sub_id_b",
    "recipient_a",
    "recipient_b",
    "committee_a",
    "committee_b",
    "election",
    "aggregate_a",
    "amount_b",
    "aggregate_b",
    "same_recipient_site",
    "same_recipient_employer",
    "source_name_a",
    "source_name_b",
    "recipient_name_a",
    "recipient_name_b",
    "image_a",
    "image_b",
]


def _signature(row: dict, committee: str) -> tuple | None:
    """Identify potential transfers before comparing given names."""
    postal = aliases._text(row["contributor_zip"])
    last = aliases._text(row["contributor_last_name"])
    amount = common.exact_amount(row["contribution_receipt_amount"])
    day = str(row["contribution_receipt_date"])
    if not last or not postal.isdigit() or len(postal) not in (5, 9) or amount <= 0:
        return None
    try:
        parsed = date.fromisoformat(day)
    except ValueError:
        return None
    period = str(row["two_year_transaction_period"])
    if day != parsed.isoformat() or period != str(parsed.year + parsed.year % 2):
        return None
    return committee, day, amount, last, postal[:5], period


def _index(recipients: Iterable[dict]) -> dict:
    """Index individual earmarks and reject conflicting receipt copies."""
    received = defaultdict(dict)
    seen = {}
    for row in recipients:
        sid = str(row["sub_id"] or "").strip()
        if not sid or seen.setdefault(sid, row) != row:
            raise ValueError("Invalid or conflicting recipient sub_id")
        if row["entity_type"] != "IND" or row["receipt_type"] != "15E":
            continue
        if row["conduit_committee_id"] not in ("", CONDUIT) or row["committee_id"] == CONDUIT:
            continue
        sig = _signature(row, row["committee_id"])
        if sig and row["committee_id"]:
            received[sig][sid] = row
    return received


def pair_receipts(sources: Iterable[dict], owners: dict, recipients: Iterable[dict]) -> dict:
    """Retain only one-to-one transfers across both ledgers."""
    received = _index(recipients)
    senders = defaultdict(list)
    for row in sources:
        if row["committee_id"] == CONDUIT and row["fec_contributor_id"]:
            sig = _signature(row, row["fec_contributor_id"])
            if sig in received:
                senders[sig].append(row)
    matches = {}
    for sig, rows in senders.items():
        if len(rows) != 1 or len(received[sig]) != 1:
            continue
        sid = str(rows[0]["sub_id"])
        if sid in owners:
            matches[sid] = rows[0], next(iter(received[sig].values()))
    return matches


def _continues(a: dict, b: dict) -> bool:
    """Check exact cumulative amounts within one election."""
    election = a["election_type"] or ""
    if not re.fullmatch(r"[PCGROS][0-9]{4}", election):
        return False
    if int(election[1:]) not in (int(a["two_year_transaction_period"]), int(a["two_year_transaction_period"]) - 1):
        return False
    if not all(row["contributor_aggregate_ytd"] for row in (a, b)):
        return False
    if any(a[k] != b[k] for k in ("committee_id", "two_year_transaction_period", "election_type")):
        return False
    if a["contribution_receipt_date"][:10] >= b["contribution_receipt_date"][:10]:
        return False
    previous = common.exact_amount(a["contributor_aggregate_ytd"])
    final = common.exact_amount(b["contributor_aggregate_ytd"])
    return (
        previous >= common.exact_amount(a["contribution_receipt_amount"])
        and previous + common.exact_amount(b["contribution_receipt_amount"]) == final
    )


def _name_site(row: dict) -> tuple | None:
    """Require a full reported name and usable address."""
    site = aliases._site(row)
    name = aliases._text(row["contributor_name"])
    return (name, site) if name and site else None


def _cross_reports(matches: dict, owners: dict, sources: Iterable[dict]) -> Iterator[tuple]:
    """Find distinct source identities matching a recipient's spelling."""
    targets = defaultdict(dict)
    needed = {_name_site(row) for _, row in matches.values()} - {None}
    for row in sources:
        sid = str(row["sub_id"])
        if sid not in owners:
            continue
        key = _name_site(row)
        if key in needed:
            targets[key].setdefault(owners[sid], row)
    for sid, (left, recipient) in matches.items():
        other = targets.get(_name_site(recipient), {})
        if len(other) != 1 or owners[sid] in other:
            continue
        owner, right = next(iter(other.items()))
        yield (
            "recipient_to_source",
            owners[sid],
            owner,
            sid,
            right["sub_id"],
            recipient["sub_id"],
            "",
            recipient["committee_id"],
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            left["contributor_name"],
            right["contributor_name"],
            recipient["contributor_name"],
            "",
            recipient["image_number"],
            "",
        )


def _sequences(records: Iterable[dict]) -> set:
    """Include unmatched receipts when checking adjacency and same-day ambiguity."""
    streams = defaultdict(dict)
    for row in records:
        if row["entity_type"] != "IND" or row["receipt_type"] != "15E":
            continue
        name = aliases._text(row["contributor_name"])
        stream = name, row["committee_id"], str(row["two_year_transaction_period"]), row["election_type"]
        streams[stream][row["sub_id"]] = row
    pairs = set()
    for history in streams.values():
        ordered = sorted(history.values(), key=lambda row: row["contribution_receipt_date"])
        counts = Counter(row["contribution_receipt_date"] for row in ordered)
        for a, b in pairwise(ordered):
            if counts[a["contribution_receipt_date"]] != 1 or counts[b["contribution_receipt_date"]] != 1:
                continue
            if _signature(a, a["committee_id"]) and _signature(b, b["committee_id"]) and _continues(a, b):
                pairs.add((a["sub_id"], b["sub_id"]))
    return pairs


def evidence(
    matches: dict, owners: dict, sources: Iterable[dict], history: Iterable[dict] | None = None
) -> Iterator[tuple]:
    """Compare names, addresses and election totals across identities."""
    yield from _cross_reports(matches, owners, sources)
    sequences = _sequences(history if history is not None else (row for _, row in matches.values()))
    groups = defaultdict(list)
    for sid, (_, row) in matches.items():
        name = aliases._text(row["contributor_name"])
        if name:
            groups[name].append(sid)
    for ids in groups.values():
        if len({owners[i] for i in ids}) < 2:
            continue
        ids.sort(key=lambda h: (matches[h][1]["contribution_receipt_date"], h))
        for i, j in combinations(ids, 2):
            if owners[i] == owners[j]:
                continue
            left, a = matches[i]
            right, b = matches[j]
            site = bool(aliases._site(a)) and aliases._site(a) == aliases._site(b)
            work = bool(aliases._work(a)) and aliases._work(a) == aliases._work(b)
            cumulative = (a["sub_id"], b["sub_id"]) in sequences
            if not (site or cumulative):
                continue
            yield (
                "aggregate" if cumulative else "recipient_site",
                owners[i],
                owners[j],
                i,
                j,
                a["sub_id"],
                b["sub_id"],
                a["committee_id"],
                b["committee_id"],
                a["election_type"] if cumulative else "",
                a["contributor_aggregate_ytd"],
                b["contribution_receipt_amount"],
                b["contributor_aggregate_ytd"],
                site,
                work,
                left["contributor_name"],
                right["contributor_name"],
                a["contributor_name"],
                b["contributor_name"],
                a["image_number"],
                b["image_number"],
            )


def _standard_site(row: dict) -> tuple | None:
    """Compare competing addresses without changing either ledger."""
    site = aliases._site(row)
    if not site:
        return None
    street, unit = addresses.standardize_street(
        row["contributor_street_1"], row["contributor_street_2"], "", site[2], site[3], for_matching=True
    )
    return aliases._text(row["contributor_name"]), street, addresses.get_unit_core(unit), site[2], site[3]


def _flags(row: dict, targets: dict, archived: set) -> str:
    """Expose family conflicts and existing separations for reviewers."""
    flags = []
    pair = frozenset((row["donor_key_a"], row["donor_key_b"]))
    if pair in archived:
        flags.append("separate_filings")
    names = [
        proof.read_filed_name(row[k])
        for k in ("source_name_a", "source_name_b", "recipient_name_a", "recipient_name_b")
        if row[k]
    ]
    if len({n.suffix for n in names}) > 1:
        flags.append("generation")
    if len({n.first for n in names}) > 1 or any(not n.first for n in names):
        flags.append("given_name")
    if len({n.middle for n in names if n.middle}) > 1:
        flags.append("middle_name")
    if (targets.get(row["recipient_a"], set()) | targets.get(row["recipient_b"], set())) - pair:
        flags.append("third_owner")
    return "|".join(flags)


def _review_flags(report: pd.DataFrame, sources: list, owners: dict, recipients: list) -> list:
    """Flag conflicting evidence without deleting the underlying comparison."""
    ids = set(report.recipient_a) | set(report.recipient_b)
    locations = {r["sub_id"]: _standard_site(r) for r in recipients if r["sub_id"] in ids}
    relevant = {site[0] for site in locations.values() if site}
    targets = defaultdict(set)
    for row in sources:
        if row["sub_id"] not in owners or aliases._text(row["contributor_name"]) not in relevant:
            continue
        if site := _standard_site(row):
            targets[site].add(owners[row["sub_id"]])
    by_receipt = {sid: targets[site] for sid, site in locations.items()}
    rules = common.read_text_csv(paths.IDENTITY_RULES)
    archived = {
        frozenset((owners[r.sub_id_a], owners[r.sub_id_b]))
        for r in rules[rules.action.eq("separate_filings")].itertuples()
        if r.sub_id_a in owners and r.sub_id_b in owners
    }
    return [_flags(row, by_receipt, archived) for row in report.to_dict("records")]


def review(raw: pd.DataFrame, output: pd.DataFrame) -> pd.DataFrame:
    """Generate review evidence without mutating donor assignments."""
    people = output.loc[common.find_confirmed_people(output)]
    owners = dict(zip(people["sub_id"], people["donor_key"], strict=True))
    recipients = common.read_text_csv(paths.REFERENCE_DIR / "recipient_receipts.csv")
    selected = raw["sub_id"].isin(owners) | (raw["committee_id"].eq(CONDUIT) & raw["fec_contributor_id"].notna())
    sources = raw.loc[selected].fillna("").to_dict("records")
    records = recipients.to_dict("records")
    matches = pair_receipts(sources, owners, records)
    report = pd.DataFrame(evidence(matches, owners, sources, records), columns=FIELDS)
    report["review_flags"] = _review_flags(report, sources, owners, records)
    return report
