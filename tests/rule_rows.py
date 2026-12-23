"""Reviewed rule rows a test writes and reads itself."""

import csv
import tempfile
from pathlib import Path

from fec.matching import keys
from fec.shared import rules

REVIEWED = {"review_status": "verified_fec", "reviewed_at": "2026-01-01"}


# Write rows to a rule file and read them back.
def rule_rows(name: str, *rows: dict) -> list[dict]:
    with tempfile.TemporaryDirectory() as folder:
        with open(Path(folder) / name, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=rules.RULE_FILES[name][0])
            writer.writeheader()
            writer.writerows(rows)
        return rules.read_rule_rows(Path(folder) / name)


# Read donor identity rules given as dicts, reviewed by default.
def identity_rules(*rows: dict) -> keys.IdentityRules:
    reviewed = REVIEWED | {"source": "test"}
    return keys.build_identity_rules(rule_rows("identity_rules.csv", *(reviewed | row for row in rows)))
