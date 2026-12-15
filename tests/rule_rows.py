"""Reviewed rows a test writes itself: no code test reads data/rules, so a reviewed row never turns one red.

Each helper writes the rows to a file of the same name in a folder of its own and reads them with the reader the
commands use (fec.rules.read_rule_rows), so a row a test writes passes the same check as a reviewed one.
"""

import csv
import tempfile
from pathlib import Path

import pandas as pd

from fec.cleaning.addresses.address_rules import build_address_fixes
from fec.cleaning.contributor_names import build_name_rules
from fec.cleaning.filing_corrections import build_filing_corrections
from fec.cleaning.work.company_evidence import WorkRules, work_rules
from fec.cleaning.work.company_names import CompanyNames, build_company_names
from fec.cleaning.work.occupations import Occupations, build_occupations
from fec.matching.identity_rules import IdentityRules, build_identity_rules
from fec.rules import RULE_FILES, Rules, read_rule_rows


def rule_rows(name: str, *rows: dict) -> list[dict]:
    """Write these rows to a file of data/rules' shape named name, and read them back as the commands do."""
    with tempfile.TemporaryDirectory() as folder:
        with open(Path(folder) / name, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=RULE_FILES[name][0].split())
            writer.writeheader()
            writer.writerows(rows)
        return read_rule_rows(name, Path(folder))


def company_names(*rows: tuple[str, ...]) -> CompanyNames:
    """Read employer rules given as (variant, canonical[, action[, anchor_sub_id]]); a rename by default."""
    written = []
    for variant, canonical, *rest in rows:
        action = rest[0] if rest else "rename"
        anchor = rest[1] if len(rest) > 1 else ""
        written.append(
            {"variant": variant, "canonical": canonical, "action": action, "anchor_sub_id": anchor, "source": "test"}
        )
    return build_company_names(rule_rows("employer_rules.csv", *written))


def occupations(*rows: dict) -> Occupations:
    """Read rows of occupations.csv, each a dict of the cells it fills."""
    return build_occupations(rule_rows("occupations.csv", *({"source": "test"} | row for row in rows)))


def work(
    *company_rows: tuple[str, ...], categories: dict[str, str] | None = None, occupation_rows: tuple = ()
) -> WorkRules:
    """Return the work rules of these company name rows, occupation categories and occupation rows (none by default)."""
    category_rows = [{"text": text, "category": category} for text, category in (categories or {}).items()]
    return work_rules(company_names(*company_rows), occupations(*category_rows, *occupation_rows))


def _identity_rows(*rows: dict) -> list[dict]:
    # The review columns are filled in for the actions that need them.
    reviewed = {"review_status": "verified_fec", "reviewed_at": "2026-01-01", "source": "test"}
    filled = [row if row["action"] in ("name_fix", "entity_type") else reviewed | row for row in rows]
    return rule_rows("identity_rules.csv", *({"source": "test"} | row for row in filled))


def identity_rules(*rows: dict) -> IdentityRules:
    """Read donor identity rules: each row gives its action and fields."""
    return build_identity_rules(_identity_rows(*rows))


def name_rules(*rows: dict) -> dict:
    """Read the name rows of identity_rules.csv (name_fix, entity_type), each a dict of the cells it fills."""
    return build_name_rules(_identity_rows(*rows))


def address_fixes(*rows: dict) -> pd.DataFrame:
    """Read address fix rows, each a dict of the cells it fills."""
    return build_address_fixes(rule_rows("address_rules.csv", *({"action": "fix", "source": "test"} | r for r in rows)))


def filing_corrections(*rows: dict, company_rows: tuple = ()) -> pd.DataFrame:
    """Read filing corrections, each row a dict of the cells it fills."""
    written = ({"source": "test"} | row for row in rows)
    return build_filing_corrections(rule_rows("filing_corrections.csv", *written), work(*company_rows))


def no_rules() -> Rules:
    """Return rules with no reviewed row at all."""
    return Rules(
        identity=IdentityRules(),
        contributor_names=name_rules(),
        address_rules=address_fixes(),
        foreign_filings=frozenset(),
        work=work(),
        filing_corrections=filing_corrections(),
        previous_employers=(),
    )
