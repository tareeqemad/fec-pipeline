"""Reviewed rows a test writes itself: no code test reads data/rules, so a reviewed row never turns one red.

Each helper writes the rows to a CSV in a folder of its own and reads them with the reader the commands use.
"""

import csv
import tempfile
from pathlib import Path

import pandas as pd

from fec.cleaning.addresses.address_rules import read_address_rules
from fec.cleaning.contributor_names import read_contributor_name_rules
from fec.cleaning.filing_corrections import read_filing_corrections
from fec.cleaning.work.company_evidence import WorkRules, work_rules
from fec.cleaning.work.company_names import CompanyNames, read_company_names
from fec.matching.identity_rules import IdentityRules, read_identity_rules
from fec.rules import Rules

# The header of each rules file, as in data/rules.
EMPLOYER_NAME_COLUMNS = ["variant", "canonical", "source", "action", "anchor_sub_id"]
IDENTITY_COLUMNS = [
    "action",
    "group",
    "sub_id_a",
    "sub_id_b",
    "name_a",
    "name_b",
    "city_a",
    "state_a",
    "zip_a",
    "city_b",
    "state_b",
    "zip_b",
    "review_status",
    "reviewed_at",
    "source",
    "sub_id",
    "street_a",
    "canonical_name",
    "anchor_sub_id",
]
ADDRESS_COLUMNS = [
    "match_street",
    "match_state",
    "match_zip",
    "street",
    "unit",
    "city",
    "state",
    "zip",
    "source",
    "match_unit",
    "match_sub_id",
]
FILING_CORRECTION_COLUMNS = [
    "sub_id",
    "contributor_employer",
    "contributor_occupation",
    "note",
    "source",
    "occupation_category",
]
CONTRIBUTOR_NAME_COLUMNS = ["rule_type", "sub_id", "raw_value", "corrected_value", "entity_type", "source"]


def _read_written(reader, columns: list[str], rows: list[dict]):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "rules.csv"
        with open(path, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)
        return reader(path)


def company_names(*rows: tuple[str, ...]) -> CompanyNames:
    """Read employer name rules given as (variant, canonical[, action[, anchor_sub_id]]); a rename by default."""
    written = []
    for variant, canonical, *rest in rows:
        action = rest[0] if rest else "rename"
        anchor = rest[1] if len(rest) > 1 else ""
        written.append(
            {"variant": variant, "canonical": canonical, "action": action, "anchor_sub_id": anchor, "source": "test"}
        )
    return _read_written(read_company_names, EMPLOYER_NAME_COLUMNS, written)


def work(*company_rows: tuple[str, ...], categories: dict[str, str] | None = None) -> WorkRules:
    """Return the work rules of these company name rows and occupation categories (none by default)."""
    return work_rules(company_names(*company_rows), categories or {})


def identity_rules(*rows: dict) -> IdentityRules:
    """Read donor identity rules: each row gives its action and fields; the review columns are filled in."""
    reviewed = {"review_status": "verified_fec", "reviewed_at": "2026-01-01", "source": "test"}
    return _read_written(read_identity_rules, IDENTITY_COLUMNS, [reviewed | row for row in rows])


def filing_corrections(*rows: dict, company_rows: tuple = ()) -> pd.DataFrame:
    """Read filing corrections, each row a dict of the cells it fills."""
    names = company_names(*company_rows)
    return _read_written(lambda path: read_filing_corrections(names, path), FILING_CORRECTION_COLUMNS, list(rows))


def contributor_name_rules(*rows: dict) -> dict:
    """Read contributor name rules, each row a dict of the cells it fills."""
    return _read_written(read_contributor_name_rules, CONTRIBUTOR_NAME_COLUMNS, list(rows))


def no_rules() -> Rules:
    """Return rules with no reviewed row at all."""
    work_of_none = work()
    return Rules(
        identity=IdentityRules(),
        contributor_names=contributor_name_rules(),
        address_rules=_read_written(read_address_rules, ADDRESS_COLUMNS, []),
        foreign_filings=frozenset(),
        work=work_of_none,
        filing_corrections=_read_written(
            lambda path: read_filing_corrections(work_of_none.company_names, path), FILING_CORRECTION_COLUMNS, []
        ),
        previous_employers=(),
    )
