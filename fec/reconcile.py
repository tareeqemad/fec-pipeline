"""Audit a cleaned release against raw receipts and prior assignments."""

import argparse
import json
from pathlib import Path

import pandas as pd

from fec import common, paths, publication, rules
from fec.match import keys

AMOUNT = "contribution_receipt_amount"
LEDGER = ["transaction_id", "two_year_transaction_period", "contribution_receipt_date", "recipient_committee", AMOUNT]
ASSIGNMENT = ["donor_key", "identity_status", "entity_type"]
PLACE = ["contributor_name", "contributor_city", "contributor_state", "contributor_zip"]


def cents(value: str) -> int:
    """Require finite signed values representable exactly in cents."""
    return int(common.exact_amount(value) * 100)


def read_receipts(path: Path, *, raw: bool = False) -> pd.DataFrame:
    """Read unique receipts without converting identifiers to numbers."""
    columns = ["sub_id", *LEDGER, *ASSIGNMENT]
    if raw:
        columns = ["sub_id", *LEDGER, *PLACE, "committee_id"]
        columns.remove("recipient_committee")
    frame = pd.read_csv(path, dtype=str, keep_default_na=False, usecols=columns)
    if frame.empty or frame.sub_id.str.strip().eq("").any() or frame.sub_id.duplicated().any():
        raise ValueError(f"{path} requires unique nonempty sub_id values")
    if raw:
        frame["recipient_committee"] = frame.committee_id.map(common.map_committee_names())
        if frame.recipient_committee.isna().any():
            raise ValueError("Unmapped raw committee")
    elif frame.donor_key.str.strip().eq("").any() or not frame.identity_status.isin(["held", "confirmed"]).all():
        raise ValueError(f"Invalid key or status in {path}")
    frame[AMOUNT] = frame[AMOUNT].map(cents).astype(object)
    return frame.set_index("sub_id").sort_index()


def check_ledger(raw: pd.DataFrame, cleaned: pd.DataFrame, label: str) -> None:
    """Reject changed receipt membership or individual ledger values."""
    difference = raw.index.symmetric_difference(cleaned.index)
    if len(difference):
        raise ValueError(f"{label} changed {len(difference)} receipt IDs, including {difference[0]}")
    for field in LEDGER:
        changed = raw[field].ne(cleaned[field])
        if changed.any():
            raise ValueError(f"{label} changed {field} on {changed.sum()} receipts including {changed.idxmax()}")


def branching(source: pd.Series, target: pd.Series) -> dict:
    """Identify keys spanning multiple keys in another partition."""
    pairs = pd.DataFrame({"source": source, "target": target}).drop_duplicates()
    multiple = pairs[pairs.source.duplicated(keep=False)]
    return multiple.groupby("source").target.agg(sorted).to_dict()


def eligible(frame: pd.DataFrame) -> pd.Series:
    """Net all confirmed individual receipts across committees and periods."""
    people = frame[frame.identity_status.eq("confirmed") & frame.entity_type.eq("INDIVIDUAL")]
    return people.groupby("donor_key")[AMOUNT].sum()


def thresholds(before: pd.DataFrame, after: pd.DataFrame) -> dict:
    """Report qualifying key changes and signed totals in cents."""
    prior, current = eligible(before), eligible(after)
    report = {}
    for dollars in (500, 100000):
        old = prior[prior >= 100 * dollars]
        new = current[current >= 100 * dollars]
        report[str(dollars)] = {
            "before": len(old),
            "after": len(new),
            "before_cents": int(old.sum()),
            "after_cents": int(new.sum()),
            "entered": new.loc[new.index.difference(old.index)].to_dict(),
            "exited": old.loc[old.index.difference(new.index)].to_dict(),
        }
    return report


def separated_keys(places: pd.DataFrame, side: tuple) -> set[str]:
    """Find assigned keys matching one filed separation side."""
    subset = places.loc[places.contributor_name.eq(side[0])]
    for field, value in zip(PLACE[1:], side[1:], strict=True):
        if value:
            subset = subset[subset[field].eq(value)]
    return set(subset.donor_key)


def separations(raw: pd.DataFrame, current: pd.DataFrame, decisions: list[dict]) -> dict:
    """Check filing anchors and name or place restrictions."""
    names = [r for r in decisions if r["action"] == "separate"]
    anchors = [r for r in decisions if r["action"] == "separate_filings"]
    wanted = {common.uppercase_text(r[f"name_{side}"]) for r in names for side in ("a", "b")}
    mask = current.entity_type.eq("INDIVIDUAL") & raw.contributor_name.map(common.uppercase_text).isin(wanted)
    places = raw.loc[mask, PLACE].map(common.uppercase_text)
    places["contributor_zip"] = places.contributor_zip.str[:5]
    places["donor_key"] = current.donor_key
    distinct = places.drop_duplicates([*PLACE, "donor_key"])
    repeated = distinct.duplicated(["donor_key", "contributor_name"], keep=False)
    multi_place = set(zip(distinct.loc[repeated, "donor_key"], distinct.loc[repeated, "contributor_name"], strict=True))
    violations = []
    assigned = current.donor_key.to_dict()
    for row in anchors:
        a, b = row["sub_id_a"], row["sub_id_b"]
        if a not in assigned or b not in assigned or assigned[a] == assigned[b]:
            violations.append([a, b])
    for row in names:
        left, right = keys.separation_sides(row)
        shared = separated_keys(places, left) & separated_keys(places, right)
        if left == right:
            shared = {k for k in shared if (k, left[0]) in multi_place}
        if shared:
            violations.append([row["where"], *sorted(shared)])
    return {"filing_pairs": len(anchors), "name_pairs": len(names), "violations": violations}


def compare(raw: pd.DataFrame, before: pd.DataFrame, after: pd.DataFrame, decisions: list[dict]) -> dict:
    """Compare assignments only after both ledgers reconcile exactly."""
    check_ledger(raw, before, "baseline")
    check_ledger(raw, after, "current")
    status = before.identity_status.ne(after.identity_status)
    entity = before.entity_type.ne(after.entity_type)
    joined = branching(after.donor_key, before.donor_key)
    blocked = separations(raw, after, decisions)
    intact = not (joined or status.any() or entity.any() or blocked["violations"])
    changed = before.donor_key.ne(after.donor_key)
    return {
        "passed": intact and not changed.any(),
        "ledger_matched": True,
        "identity_review_required": bool(not intact or changed.any()),
        "receipts": len(raw),
        "signed_cents": int(raw[AMOUNT].sum()),
        "changed_keys_receipts": int(changed.sum()),
        "splits": branching(before.donor_key, after.donor_key),
        "joins": joined,
        "status_changes": after.loc[status, "identity_status"].to_dict(),
        "entity_changes": after.loc[entity, "entity_type"].to_dict(),
        "thresholds": thresholds(before, after),
        "separations": blocked,
    }


def main() -> None:
    """Print JSON and fail on forbidden release changes."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--raw", type=Path, default=paths.RAW_FILINGS)
    parser.add_argument("--current", type=Path, default=paths.CLEANED_FILINGS)
    args = parser.parse_args()
    try:
        publication.require_complete()
        report = compare(
            read_receipts(args.raw, raw=True),
            read_receipts(args.baseline),
            read_receipts(args.current),
            rules.read_rule_rows(paths.IDENTITY_RULES),
        )
    except (OSError, ValueError) as error:
        report = {"passed": False, "error": str(error)}
    print(json.dumps(report, indent=2, sort_keys=True))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
