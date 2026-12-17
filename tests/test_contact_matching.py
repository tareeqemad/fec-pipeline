"""Check recovery of repeated contacts on addressless receipts."""

from dataclasses import replace

import pandas as pd
import pytest

from fec.match import contacts, keys, phases


def _rows() -> pd.DataFrame:
    """Create two independent receipts with matching contact details."""
    row = {
        "sub_id": "1",
        "contributor_name": "EXAMPLE, ROBIN",
        "contributor_first_name": "ROBIN",
        "contributor_last_name": "EXAMPLE",
        "contributor_street_1": "example@example.org",
        "contributor_street_2": "",
        "contributor_city": "CITY",
        "contributor_state": "NY",
        "contributor_zip": "12345",
        "contributor_employer": "SELF",
        "contributor_occupation": "ATTORNEY",
        "fec_entity_type": "IND",
        "contribution_receipt_date": "2025-01-10",
    }
    return pd.DataFrame(
        [row, dict(row, sub_id="2", contributor_zip="123456789", contribution_receipt_date="2025-02-10")]
    )


def test_repeated_contact() -> None:
    """Allow consistent ZIP extension and repeated dates."""
    df = _rows()
    assert contacts.candidates(df.iloc[::-1]) == [("1", "2")]
    df.loc[0, "contributor_zip"] = "123459999"
    assert not contacts.candidates(df)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("contributor_name", "EXAMPLE, ROBIN JR"),
        ("contributor_name", "EXAMPLE, CHRIS"),
        ("contributor_street_2", "APT 2"),
        ("contributor_zip", "12346"),
        ("contributor_occupation", "BRAIN SURGEON"),
        ("contribution_receipt_date", "2025-01-10"),
        ("fec_entity_type", "ORG"),
    ],
)
def test_conflicting_contact(field: str, value: str) -> None:
    """Shared contacts cannot override inconsistent filings."""
    df = _rows()
    df.loc[1, field] = value
    assert not contacts.candidates(df)


def test_family_contact() -> None:
    """An additional family member invalidates the entire block."""
    df = _rows()
    df.loc[2] = df.iloc[0]
    df.loc[2, "contributor_name"] = "EXAMPLE, ROBIN SR"
    assert not contacts.candidates(df)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("contributor_street_1", ""),
        ("contributor_street_1", "1234"),
        ("contributor_street_1", "info@example.org"),
        ("contributor_occupation", "RETIRED"),
    ],
)
def test_generic(field: str, value: str) -> None:
    """Generic fields cannot establish identity."""
    df = _rows()
    df[field] = value
    assert not contacts.candidates(df)


@pytest.mark.parametrize("separate", [False, True])
def test_contact_guard(separate: bool) -> None:
    """Respect explicit separation even with exact contact evidence."""
    raw = _rows()
    people = raw.assign(contributor_street_1="", _company="", _generational_suffix="")
    rules = keys.build_identity_rules([])
    if separate:
        rules = replace(rules, separate_filings=(("1", "2"),))
    result, _ = phases.match_donors(people, rules, raw)
    assert result["donor_key"].nunique() == (2 if separate else 1)


def test_recorded_review_cannot_force_join() -> None:
    """Ignore past contact reviews when current evidence conflicts."""
    raw = _rows()
    raw.loc[0, "contributor_occupation"] = "ACCOUNTANT"
    people = raw.assign(contributor_street_1="", _company="", _generational_suffix="")
    rules = keys.build_identity_rules([{"action": "review_contact", "sub_id_a": "1", "sub_id_b": "2"}])
    assert rules.reviewed_contacts == (("1", "2"),)
    result, _ = phases.match_donors(people, rules, raw)
    assert result["donor_key"].nunique() == 2


@pytest.mark.parametrize("field", ["contributor_street_1", "contributor_street_2"])
def test_embedded_contact_conflict(field: str) -> None:
    """Check embedded mailbox mentions across both address fields."""
    df = _rows()
    df.loc[2] = df.iloc[0]
    df.loc[2, "sub_id"] = "3"
    df.loc[2, "contributor_name"] = "EXAMPLE, OTHER"
    df.loc[2, "contributor_street_1"] = "123 MAIN STREET"
    df.loc[2, field] = "Contact <EXAMPLE@EXAMPLE.ORG>"
    assert not contacts.candidates(df)


@pytest.mark.parametrize(
    "job", ["SELF EMPLOYED", "Self-employed", "SELF.EMPLOYED", "selfemployed", "N/A", "NOT EMPLOYED"]
)
def test_status_is_not_occupation(job: str) -> None:
    """Never count generic work status as occupational evidence."""
    assert not contacts.candidates(_rows().assign(contributor_occupation=job))
