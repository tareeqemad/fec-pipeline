"""The committees of committees.csv."""

from functools import cache

from fec.shared import files, paths


# Cache committee rows; empty CSV values become None.
@cache
def read_committees() -> list[dict]:
    rows = files.read_rows(paths.COMMITTEES)
    return [{column: (value if value != "" else None) for column, value in row.items()} for row in rows]


# Return the short names of the configured committees.
def read_committee_short_names() -> set[str]:
    return {committee["committee_short"] for committee in read_committees() if committee["committee_short"]}


# Map configured FEC committee IDs to their short names.
def map_committee_names() -> dict[str, str]:
    return {
        committee["committee_number"]: committee["committee_short"]
        for committee in read_committees()
        if committee["committee_number"]
    }
