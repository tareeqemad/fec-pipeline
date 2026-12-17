"""Recover repeated personal contacts from unusable street fields."""

import re
from collections import defaultdict

import pandas as pd

from fec.match import proof

_EMAIL = re.compile(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}", re.ASCII)
_FIELDS = ("name", "first_name", "last_name", "city", "state", "employer", "occupation")


def _consistent(rows: list[dict]) -> bool:
    """Require repeated dates and compatible complete postal evidence."""
    if len({row["contribution_receipt_date"] for row in rows if row["contribution_receipt_date"]}) < 2:
        return False
    postal = {row["contributor_zip"] for row in rows}
    if not all(re.fullmatch(r"[0-9]{5}(?:[0-9]{4})?", code) for code in postal):
        return False
    if len({code[:5] for code in postal}) != 1 or len({code for code in postal if len(code) == 9}) > 1:
        return False
    if any(row["fec_entity_type"] != "IND" or row["contributor_street_2"] for row in rows):
        return False
    facts = {tuple(row["contributor_" + field].strip().upper() for field in _FIELDS) for row in rows}
    return len(facts) == 1 and all(next(iter(facts)))


def _personal(row: dict, mailbox: str) -> bool:
    """Require an exact full name and specific occupation."""
    name = row["contributor_name"].strip().upper()
    first = row["contributor_first_name"].strip().upper()
    last = row["contributor_last_name"].strip().upper()
    if name != f"{last}, {first}" or min(len(first), len(last)) < 2:
        return False
    if set(re.findall("[A-Z0-9]+", name)) & proof.GENERATION_SUFFIXES:
        return False
    if not proof.specific_occupation(row["contributor_occupation"]):
        return False
    local = re.sub("[._-]", "", mailbox.partition("@")[0]).upper()
    return local in {last, first + last, first[0] + last, last + first} and len(local) >= 5


def candidates(raw: pd.DataFrame) -> list[tuple[str, ...]]:
    """Check every use before trusting a contact."""
    contacts = defaultdict(list)
    blocked = set()
    fields = ("contributor_street_1", "contributor_street_2")
    mask = raw[fields[0]].str.contains("@", regex=False, na=False) | raw[fields[1]].astype("string").str.contains(
        "@", regex=False, na=False
    )
    for row in raw.loc[mask].fillna("").to_dict("records"):
        mailbox = row[fields[0]].strip().lower()
        if _EMAIL.fullmatch(mailbox):
            contacts[mailbox].append(row)
        else:
            blocked.update(_EMAIL.findall(mailbox))
        blocked.update(_EMAIL.findall(row[fields[1]].lower()))
    return [
        tuple(sorted(row["sub_id"] for row in rows))
        for mailbox, rows in contacts.items()
        if mailbox not in blocked and _consistent(rows) and _personal(rows[0], mailbox)
    ]
