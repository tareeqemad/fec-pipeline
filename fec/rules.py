"""The reviewed decisions of data/rules, read once by a command and passed to the steps that apply them.

No module reads a file of data/rules when it is imported: clean.py and loader.py call read_rules, changes.py and
geocode.py the one reader they need. A test gives a step its own rows, so a reviewed row changes no code test.
"""

from dataclasses import dataclass

import pandas as pd

from fec.cleaning.addresses.address_rules import read_address_rules
from fec.cleaning.addresses.foreign_addresses import read_foreign_filings
from fec.cleaning.contributor_names import read_contributor_name_rules
from fec.cleaning.entity_types import read_entity_overrides
from fec.cleaning.filing_corrections import read_filing_corrections
from fec.cleaning.work.company_evidence import WorkRules, work_rules
from fec.cleaning.work.company_names import read_company_names
from fec.cleaning.work.occupation_categories import read_occupation_categories
from fec.cleaning.work.previous_employer import read_previous_employers
from fec.matching.identity_rules import IdentityRules, read_identity_rules


@dataclass(frozen=True)
class Rules:
    """Every file of data/rules that clean.py reads, each as its reader returns it."""

    identity: IdentityRules  # donor_identity_rules.csv
    contributor_names: dict[str, dict[str, str]]  # contributor_name_rules.csv
    entity_overrides: dict[str, str]  # entity_overrides.csv
    address_rules: pd.DataFrame  # address_rules.csv
    foreign_filings: frozenset[str]  # foreign_filings.csv
    work: WorkRules  # employer_name_rules.csv and occupation_categories.csv
    filing_corrections: pd.DataFrame  # filing_corrections.csv
    previous_employers: tuple[dict, ...]  # previous_employers.csv


def read_rules() -> Rules:
    """Read every file of data/rules that clean.py reads; a file with an invalid row stops the run."""
    work = work_rules(read_company_names(), read_occupation_categories())
    return Rules(
        identity=read_identity_rules(),
        contributor_names=read_contributor_name_rules(),
        entity_overrides=read_entity_overrides(),
        address_rules=read_address_rules(),
        foreign_filings=read_foreign_filings(),
        work=work,
        filing_corrections=read_filing_corrections(work.company_names),
        previous_employers=read_previous_employers(),
    )
