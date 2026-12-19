"""Reviewed rule rows a test writes and reads itself."""

import csv
import tempfile
from pathlib import Path

from fec import rules
from fec.match import keys

REVIEWED = {"review_status": "verified_fec", "reviewed_at": "2026-01-01"}


def rule_rows(name: str, *rows: dict) -> list[dict]:
    """Write rows to a rule file and read them back."""
    with tempfile.TemporaryDirectory() as folder:
        with open(Path(folder) / name, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=rules.RULE_FILES[name][0].split())
            writer.writeheader()
            writer.writerows(rows)
        return rules.read_rule_rows(Path(folder) / name)


def identity_rules(*rows: dict) -> keys.IdentityRules:
    """Read donor identity rules given as dicts, reviewed by default."""
    reviewed = REVIEWED | {"source": "test"}
    return keys.build_identity_rules(rule_rows("identity_rules.csv", *(reviewed | row for row in rows)))
