"""Tests of the files of data/rules themselves: each reads without error and holds only known values.

These read the reviewed files on purpose. A code test never does: it writes its own rows (tests/rule_rows.py).
"""

import csv
import re
from pathlib import Path

from fec.cleaning.contributor_names import RULE_TYPES
from fec.cleaning.work.company_names import EMPLOYER_RULE_ACTIONS
from fec.cleaning.work.occupation_categories import read_occupation_categories
from fec.common.settings import RULES_DIR
from fec.geocoding.addresses_read import read_addresses_left_as_filed
from fec.matching.identity_rules import REQUIRED_FIELDS, VALID_REVIEW_STATUSES
from fec.rules import read_rules
from fec.vocabulary.tables import CONFIG_DIR
from fec.vocabulary.work_words import VALID_CATEGORIES

# Each file of data/rules: the columns that say which case a row decides (two rows may not decide the same one),
# and the columns every row fills.
RULE_FILES = {
    "address_rules.csv": (("match_street", "match_state", "match_zip", "match_unit", "match_sub_id"), ("street",)),
    "addresses_left_as_filed.csv": (
        ("street", "city", "state", "zip", "other_street", "other_zip", "anchor_sub_id"),
        ("street", "zip"),
    ),
    "contributor_name_rules.csv": (("rule_type", "sub_id", "raw_value"), ("rule_type", "corrected_value")),
    "donor_identity_rules.csv": (
        (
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
            "sub_id",
            "street_a",
            "canonical_name",
            "anchor_sub_id",
        ),
        ("action", "review_status", "reviewed_at"),
    ),
    "employer_name_rules.csv": (("variant", "canonical", "anchor_sub_id"), ("variant", "canonical", "action")),
    "filing_corrections.csv": (("sub_id",), ("sub_id",)),
    "foreign_filings.csv": (("sub_id",), ("sub_id",)),
    "occupation_categories.csv": (("occupation",), ("occupation", "category")),
    "previous_employers.csv": (("sub_id",), ("sub_id", "previous_employer")),
}
FEC_INDIVIDUAL_CONTRIBUTIONS = "fec.gov/data/receipts/individual-contributions/"


def _rows(name: str) -> tuple[list[str], list[tuple[int, dict]]]:
    # Each row with the line it ends on, as a person finds it in an editor.
    with open(RULES_DIR / name, encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = [(reader.line_num, row) for row in reader]
        return list(reader.fieldnames or []), rows


def _cell(row: dict, column: str) -> str:
    return (row.get(column) or "").strip()


def test_every_rule_file_is_listed_and_has_one_header_of_known_columns():
    assert sorted(path.name for path in Path(RULES_DIR).glob("*.csv")) == sorted(RULE_FILES)
    for name, (key, required) in RULE_FILES.items():
        header, rows = _rows(name)
        assert len(header) == len(set(header)) and "" not in header, name
        assert set(key) | set(required) | {"source"} <= set(header), name
        # A row with more cells than the header puts them under None; one with fewer leaves None.
        uneven = [line for line, row in rows if None in row or None in row.values()]
        assert uneven == [], f"{name}: lines {uneven} do not have one cell per column"


def test_every_rule_row_fills_its_fields_and_names_its_source():
    for name, (_key, required) in RULE_FILES.items():
        _, rows = _rows(name)
        for line, row in rows:
            fields = required
            if name == "donor_identity_rules.csv":
                fields = required + REQUIRED_FIELDS.get(_cell(row, "action"), ())
            empty = [column for column in (*fields, "source") if not _cell(row, column)]
            assert empty == [], f"{name} line {line}: {', '.join(empty)} empty"


def test_every_action_rule_type_and_review_status_is_a_known_one():
    known = {
        ("donor_identity_rules.csv", "action"): set(REQUIRED_FIELDS),
        ("donor_identity_rules.csv", "review_status"): VALID_REVIEW_STATUSES,
        ("employer_name_rules.csv", "action"): set(EMPLOYER_RULE_ACTIONS),
        ("contributor_name_rules.csv", "rule_type"): set(RULE_TYPES),
    }
    for (name, column), values in known.items():
        _, rows = _rows(name)
        unknown = [(line, _cell(row, column)) for line, row in rows if _cell(row, column).lower() not in values]
        assert unknown == [], f"{name}: unknown {column} {unknown}"


def test_no_two_rows_decide_the_same_case():
    for name, (key, _required) in RULE_FILES.items():
        _, rows = _rows(name)
        first_line = {}
        for line, row in rows:
            case = tuple(_cell(row, column).upper() for column in key)
            assert case not in first_line, f"{name} line {line} repeats line {first_line[case]}"
            first_line[case] = line


def test_every_link_to_the_fec_individual_contributions_names_its_period():
    # With no two_year_transaction_period the page searches every year and can time out (CLAUDE.md).
    for name in RULE_FILES:
        _, rows = _rows(name)
        for line, row in rows:
            for link in re.findall(r"https?://\S+", " ".join(_cell(row, column) for column in row)):
                if FEC_INDIVIDUAL_CONTRIBUTIONS in link:
                    assert "two_year_transaction_period=" in link, f"{name} line {line}: {link}"


def test_every_rule_file_reads_without_an_invalid_or_conflicting_row():
    # Each reader stops on a row without its fields or source, a duplicate key (one donor_name row per filing, one
    # address rule per match) or two rows that contradict each other.
    rules = read_rules()
    assert rules.identity.merges and rules.work.company_names.aliases and len(rules.filing_corrections)
    assert read_addresses_left_as_filed()


def test_every_category_in_the_occupation_table_is_a_known_category():
    assert set(read_occupation_categories().values()) <= VALID_CATEGORIES


def test_a_shown_spelling_changes_only_the_capitals():
    # name_spellings.csv says how a word is shown (ActBlue, MacArthur); it adds no word the filing does not have.
    with open(CONFIG_DIR / "name_spellings.csv", encoding="utf-8", newline="") as handle:
        spellings = list(csv.DictReader(handle))
    assert all(row["shown_as"].upper() == row["written_as"] for row in spellings)
