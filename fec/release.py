"""Check review coverage for a specific release without changing assignments."""

import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

from fec import changes, common, paths, publication, rules

REVIEW = paths.PROJECT_ROOT / "docs" / "release"
QUALITY = (
    "address_review.csv",
    "employer_spellings.csv",
    "name_forms.csv",
    "namesake_review.csv",
    "new_occupations.csv",
)


def fingerprint(row: dict) -> str:
    """Identify report evidence independently of output ordering."""
    return hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()


def require_same(label: str, reviewed: Counter, actual: Counter) -> None:
    """Reject changed, missing or additional evidence."""
    if reviewed != actual:
        raise ValueError(
            f"{label}: {(actual - reviewed).total()} new, {(reviewed - actual).total()} missing. Recheck evidence."
        )


def pair(row: dict) -> tuple[str, str]:
    """Canonicalize a pair across differently ordered reports."""
    a, b = row["donor_key_a"], row["donor_key_b"]
    if not a or not b or a == b:
        raise ValueError("Expected two distinct donor keys")
    return min(a, b), max(a, b)


def check_pairs(owners: dict[str, str]) -> int:
    """Validate the decisions and underlying receipt ownership."""
    decisions = set()
    for name in ("pairs.csv", "postal.csv"):
        for row in common.read_rows(REVIEW / name):
            if name == "postal.csv":
                row.update(donor_key_a=row["key_a"], donor_key_b=row["key_b"])
            keys = pair(row)
            if keys in decisions or row["decision"] != "keep_separate" or not row["reason"].strip():
                raise ValueError(f"Invalid pair decision: {keys}")
            if {owners.get(row["sub_id_a"]), owners.get(row["sub_id_b"])} != set(keys):
                raise ValueError(f"Receipt ownership changed: {keys}")
            decisions.add(keys)
    signals = set()
    for file in [paths.IDENTITY_PROPOSALS_REPORT, paths.REPORTS_DIR / "recipient_review.csv", REVIEW / "declined.csv"]:
        signals.update(pair(row) for row in common.read_rows(file))
    postal = paths.REPORTS_DIR / "postal_pairs.csv"
    if postal.exists():
        signals.update(pair({"donor_key_a": r["key_a"], "donor_key_b": r["key_b"]}) for r in common.read_rows(postal))
    else:
        print("Optional ZIP scan absent. Checking archived ZIP anchors only.")
        signals.update(
            pair({"donor_key_a": r["key_a"], "donor_key_b": r["key_b"]})
            for r in common.read_rows(REVIEW / "postal.csv")
        )
    require_same("identity pairs", Counter(decisions), Counter(signals))
    return len(decisions)


def check_holds(held: dict[str, str]) -> int:
    """Require one disposition per held receipt."""
    joint = common.read_rows(paths.REPORTS_DIR / "joint_review.csv")
    recorded = common.read_rows(REVIEW / "held.csv")
    for row in recorded:
        if row["decision"] != "keep_held" or not row["reason"].strip() or not row["evidence"]:
            raise ValueError(f"Missing hold rationale: {row['sub_id']}")
    if any(held.get(row["sub_id"]) != row["donor_key"] for row in joint):
        raise ValueError("Joint receipt key changed")
    require_same("held receipts", Counter(r["sub_id"] for r in joint + recorded), Counter(held.keys()))
    return len(held)


def check_quality() -> int:
    """Verify every reviewed row against regenerated quality reports."""
    decisions = common.read_rows(REVIEW / "quality.csv")
    if any(not r["decision"] or not r["reason"].strip() for r in decisions):
        raise ValueError("Incomplete quality decision")
    reviewed = Counter((r["report"], r["sha256"]) for r in decisions)
    actual = Counter((f, fingerprint(r)) for f in QUALITY for r in common.read_rows(paths.REPORTS_DIR / f))
    require_same("quality reports", reviewed, actual)
    return len(decisions)


def check_splits() -> int:
    """Recheck splits which lack shared matching evidence."""
    decisions = {r["main_key"]: r for r in common.read_rows(REVIEW.parent / "review_283.csv")}
    count = 0
    for row in common.read_rows(paths.CHANGES_REPORT):
        if row["reviewed"] != changes.NO_SHARED_PROOF:
            continue
        prior = decisions.get(row["donor_key"])
        if (
            not prior
            or not prior["reason_ar"]
            or set(prior["after_keys"].split()) != set(row["after"].split(" + "))
            or int(prior["receipts"]) != int(row["filings"])
            or common.exact_amount(prior["signed_usd"]) != common.exact_amount(row["money"])
        ):
            raise ValueError(f"Recheck split for {row['donor_key']}")
        count += 1
    return count


def digest(path: Path) -> str:
    """Hash the files used for this review."""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main() -> None:
    """Fail closed when a release needs renewed review."""
    publication.require_complete()
    if rules.read_rules().identity.proposed_merges:
        raise ValueError("New merge proposals require review")
    for name, expected in json.loads((REVIEW / "snapshot.json").read_text()).items():
        if digest(paths.PROJECT_ROOT / name) != expected:
            raise ValueError(f"Release input or output changed: {name}. Recheck decisions.")
    owners, held = {}, {}
    with paths.CLEANED_FILINGS.open(encoding="utf-8-sig") as stream:
        for r in csv.DictReader(stream):
            target = held if r["identity_status"] == "held" else owners
            target[r["sub_id"]] = r["donor_key"]
    print(f"Verified {check_splits()} previously reviewed splits without shared proof.")
    print(
        f"Reviewed {check_pairs(owners)} pairs, {check_holds(held)} held receipts and {check_quality()} quality rows."
    )


if __name__ == "__main__":
    main()
