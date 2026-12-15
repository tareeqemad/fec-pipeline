"""Addresses a person read and left as filed (data/rules/addresses_left_as_filed.csv).

A row with no other_street is an address of address_review.csv that no map finds and stays as it is (a street
with no house number, a move on one street). A row with a donor_key and an other_street is a pair of
house_spellings.csv read as two streets or a move. Either leaves its report, so the reports hold what is still
to be read.
"""

from pathlib import Path

from fec.common.settings import ADDRESSES_LEFT_AS_FILED_CSV
from fec.vocabulary.tables import read_rows


def read_addresses_left_as_filed(path: Path = ADDRESSES_LEFT_AS_FILED_CSV) -> tuple[dict, ...]:
    """Read addresses_left_as_filed.csv, one dict per row."""
    return tuple(read_rows(path))


def addresses_left_as_filed(rows: tuple[dict, ...]) -> set[str]:
    """Return the cache keys (street|city|state|zip) of the addresses read and left as filed."""
    return {"|".join((row["street"], row["city"], row["state"], row["zip"])) for row in rows if not row["other_street"]}


def house_pairs_left_as_filed(rows: tuple[dict, ...]) -> set[tuple]:
    """Return (donor_key, street, zip, other street, other zip) for each house pair read, both ways round."""
    pairs = set()
    for row in rows:
        if row["other_street"]:
            other_zip = row["other_zip"] or row["zip"]
            pairs.add((row["donor_key"], row["street"], row["zip"], row["other_street"], other_zip))
            pairs.add((row["donor_key"], row["other_street"], other_zip, row["street"], row["zip"]))
    return pairs
