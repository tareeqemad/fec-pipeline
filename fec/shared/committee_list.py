"""The committees of committees.csv."""

from functools import cache

from fec.shared import files, paths


# Read the committee rows once.
@cache
def read_committees() -> list[dict]:
    return files.read_rows(paths.COMMITTEES)


# Return the short names of the configured committees.
def read_committee_short_names() -> set[str]:
    return {committee["committee_short"] for committee in read_committees()}


# Map configured FEC committee IDs to their short names.
def map_committee_names() -> dict[str, str]:
    return {committee["committee_number"]: committee["committee_short"] for committee in read_committees()}
