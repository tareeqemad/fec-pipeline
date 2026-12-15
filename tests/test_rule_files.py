"""Tests of the files of data/rules themselves: each reads without error and holds only known values.

These read the reviewed files on purpose. A code test never does: it writes its own rows (tests/rule_rows.py).
"""

from fec.cleaning.work.occupation_categories import read_occupation_categories
from fec.geocoding.addresses_read import read_addresses_left_as_filed
from fec.rules import read_rules
from fec.vocabulary.work_words import VALID_CATEGORIES


def test_every_rule_file_reads_without_an_invalid_or_conflicting_row():
    # Each reader stops on a row without its fields or source, a duplicate key (one donor_name row per key, one
    # address rule per match) or two rows that contradict each other.
    rules = read_rules()
    assert rules.identity.key_merges and rules.work.company_names.aliases and len(rules.filing_corrections)
    assert read_addresses_left_as_filed()


def test_every_category_in_the_occupation_table_is_a_known_category():
    assert set(read_occupation_categories().values()) <= VALID_CATEGORIES
