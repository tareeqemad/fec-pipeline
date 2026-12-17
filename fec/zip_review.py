"""Review postal labels and potential splits without changing identities."""

import argparse
import csv
import re
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from typing import NamedTuple

from fec import common, paths, publication
from fec.match import aliases, proof

VALID = {"primary", "accepted", "abbreviation"}
LIMIT = 100_000


class Place(NamedTuple):
    """Keep alternative cities scoped to a single postal code."""

    state: str
    primary: str
    aliases: frozenset[str]
    retired: bool


def reference(path: Path) -> dict[str, Place]:
    """Read one unambiguous record per five-digit ZIP."""
    result = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            code = row["zip"].strip()
            if not re.fullmatch("[0-9]{5}", code) or code in result or row["decommissioned"] not in {"0", "1"}:
                raise ValueError(f"Invalid or duplicate ZIP: {code}")
            aliases = frozenset(c.strip().upper() for c in row["acceptable_cities"].split(",") if c.strip())
            result[code] = Place(
                row["state"].strip().upper(), row["primary_city"].strip().upper(), aliases, row["decommissioned"] == "1"
            )
    if not result:
        raise ValueError("Empty ZIP reference")
    return result


def expand(city: str) -> str:
    """Flag common leading abbreviations separately from accepted aliases."""
    token, _, rest = city.partition(" ")
    return {"ST": "SAINT", "FT": "FORT", "MT": "MOUNT"}.get(token.rstrip("."), token) + " " + rest


def classify(place: Place | None, state: str, city: str) -> str:
    """Check state before considering any city spelling."""
    if state == "ZZ":
        return "foreign"
    if not place:
        return "unknown_zip"
    if place.retired:
        return "retired"
    if not state or not city:
        return "missing"
    if state != place.state:
        return "state_conflict"
    if city == place.primary:
        return "primary"
    if city in place.aliases:
        return "accepted"
    if any(expand(city) == expand(label) for label in (place.primary, *place.aliases)):
        return "abbreviation"
    return "city_review"


def location(row: dict, lookup: dict) -> tuple:
    """Validate the entire postal value before taking ZIP5."""
    state, city, postal = (row["contributor_" + part].strip().upper() for part in ("state", "city", "zip"))
    code = postal[:5] if re.fullmatch(r"[0-9]{5}(?:-?[0-9]{4})?", postal) else ""
    place = lookup.get(code)
    return state, city, code, place.primary if place else "", classify(place, state, city)


def collect(raw: Path, cleaned: Path, lookup: dict) -> tuple:
    """Check receipt alignment and index only confirmed individual filings."""
    totals = Counter()
    labels = []
    groups = defaultdict(dict)
    seen = set()
    with raw.open(newline="", encoding="utf-8-sig") as a, cleaned.open(newline="", encoding="utf-8-sig") as b:
        for filed, row in zip(csv.DictReader(a), csv.DictReader(b), strict=True):
            sid = row["sub_id"]
            if not sid.strip() or sid in seen:
                raise ValueError(f"Missing or repeated receipt: {sid}")
            seen.add(sid)
            amount = common.exact_amount(row["contribution_receipt_amount"])
            if filed["sub_id"] != row["sub_id"] or amount != common.exact_amount(filed["contribution_receipt_amount"]):
                raise ValueError(f"Receipt mismatch: {row['sub_id']}")
            if row["identity_status"] != "confirmed" or row["entity_type"] != "INDIVIDUAL":
                continue
            key = row["donor_key"]
            totals[key] += amount
            original = location(filed, lookup)
            labels.append((key, row["sub_id"], amount, *original, *location(row, lookup)))
            state, city, code, _, status = original
            name = proof.read_filed_name(filed["contributor_name"])
            if status in VALID and name.first and name.last:
                signature = (key, filed["contributor_name"], city, status, aliases._site(filed))
                examples = groups[state, code, name.last]
                examples[signature] = min(sid, examples.get(signature, sid))
    return totals, sorted(labels), groups


def candidates(groups: dict, totals: Counter) -> list:
    """Keep one example per pair, prioritizing differing city labels."""
    best = {}
    for (state, code, _), examples in sorted(groups.items()):
        for ((a, na, ca, sa, site_a), ida), ((b, nb, cb, sb, site_b), idb) in combinations(sorted(examples.items()), 2):
            if a == b:
                continue
            first = proof.read_filed_name(na)
            second = proof.read_filed_name(nb)
            same_site = bool(site_a and site_a == site_b)
            if first.first[0] != second.first[0] and not same_site:
                continue
            tier = "high" if max(totals[a], totals[b]) >= LIMIT else "below"
            if tier == "below" and totals[a] + totals[b] >= LIMIT:
                tier = "crossing"
            rank = (ca != cb, first.first == second.first, same_site)
            if (a, b) not in best or rank > best[a, b][0]:
                best[a, b] = (
                    rank,
                    (
                        tier,
                        a,
                        b,
                        totals[a],
                        totals[b],
                        na,
                        nb,
                        state,
                        code,
                        ca,
                        cb,
                        sa,
                        sb,
                        *rank,
                        first.suffix,
                        second.suffix,
                        ida,
                        idb,
                    ),
                )
    return sorted((item[1] for item in best.values()), key=lambda r: (-max(r[3:5]), r[1], r[2]))


def main() -> None:
    """Export diagnostic tables outside production cleaning."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    args = parser.parse_args()
    publication.require_complete()
    totals, labels, groups = collect(paths.RAW_FILINGS, paths.CLEANED_FILINGS, reference(args.reference))
    pairs = candidates(groups, totals)
    paths.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    fields = ["state", "city", "zip5", "primary_city", "status"]
    with (paths.REPORTS_DIR / "postal_labels.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["donor_key", "sub_id", "amount", "total", *["filed_" + f for f in fields], *fields])
        writer.writerows((k, i, v, totals[k], *rest) for k, i, v, *rest in labels)
    with (paths.REPORTS_DIR / "postal_pairs.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "tier",
                "key_a",
                "key_b",
                "total_a",
                "total_b",
                "name_a",
                "name_b",
                "state",
                "zip5",
                "city_a",
                "city_b",
                "status_a",
                "status_b",
                "different_city",
                "same_first",
                "same_site",
                "suffix_a",
                "suffix_b",
                "sub_id_a",
                "sub_id_b",
            ]
        )
        writer.writerows(pairs)
    print(len(labels), "receipts,", len(totals), "people,", len(pairs), "pairs for review")


if __name__ == "__main__":
    main()
