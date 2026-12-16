"""Reviewed rule rows a test writes and reads itself."""

import csv
import tempfile
from pathlib import Path

import pandas as pd

from fec import rules
from fec.clean import addresses, names, work
from fec.match import keys


def rule_rows(name: str, *rows: dict) -> list[dict]:
    """Write rows to a rule file and read them back."""
    with tempfile.TemporaryDirectory() as folder:
        with open(Path(folder) / name, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=rules.RULE_FILES[name][0].split())
            writer.writeheader()
            writer.writerows(rows)
        return rules.read_rule_rows(name, Path(folder))


def company_names(*rows: tuple[str, ...]) -> work.CompanyNames:
    """Read employer rules given as tuples; rename by default."""
    written = []
    for variant, canonical, *rest in rows:
        action = rest[0] if rest else "rename"
        anchor = rest[1] if len(rest) > 1 else ""
        written.append(
            {"variant": variant, "canonical": canonical, "action": action, "anchor_sub_id": anchor, "source": "test"}
        )
    return work.build_company_names(rule_rows("employer_rules.csv", *written))


def occupations(*rows: dict) -> work.Occupations:
    """Read rows of occupations.csv given as dicts."""
    return work.build_occupations(rule_rows("occupations.csv", *({"source": "test"} | row for row in rows)))


def work_rules(
    *company_rows: tuple[str, ...], categories: dict[str, str] | None = None, occupation_rows: tuple = ()
) -> work.WorkRules:
    """Return the work rules of these rows."""
    category_rows = [{"text": text, "category": category} for text, category in (categories or {}).items()]
    return work.WorkRules(company_names(*company_rows), occupations(*category_rows, *occupation_rows))


def _identity_rows(*rows: dict) -> list[dict]:
    """Read identity rows given as dicts."""
    reviewed = {"review_status": "verified_fec", "reviewed_at": "2026-01-01", "source": "test"}
    filled = [row if row["action"] in ("name_fix", "entity_type") else reviewed | row for row in rows]
    return rule_rows("identity_rules.csv", *({"source": "test"} | row for row in filled))


def identity_rules(*rows: dict) -> keys.IdentityRules:
    """Read donor identity rules given as dicts."""
    return keys.build_identity_rules(_identity_rows(*rows))


def name_rules(*rows: dict) -> dict:
    """Read name_fix and entity_type rows given as dicts."""
    return names.build_name_rules(_identity_rows(*rows))


def address_fixes(*rows: dict) -> pd.DataFrame:
    """Read address fix rows given as dicts."""
    return addresses.build_address_fixes(
        rule_rows("address_rules.csv", *({"action": "fix", "source": "test"} | r for r in rows))
    )


def filing_corrections(*rows: dict) -> pd.DataFrame:
    """Read filing correction rows given as dicts."""
    written = ({"source": "test"} | row for row in rows)
    return rules.build_filing_corrections(rule_rows("filing_corrections.csv", *written))


def no_rules() -> rules.Rules:
    """Return rules with no reviewed row at all."""
    return rules.Rules(
        identity=keys.IdentityRules(),
        contributor_names=name_rules(),
        address_rules=address_fixes(),
        foreign_filings=frozenset(),
        work_rules=work_rules(),
        filing_corrections=filing_corrections(),
        previous_employers=(),
        named_filings=(),
    )
