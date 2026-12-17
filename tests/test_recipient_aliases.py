"""Exercise corroboration and ambiguity on synthetic receipts."""

import pytest

from fec.match import aliases


def _example() -> tuple:
    """Build two linked transfers and an alternate filing."""
    rows = {}
    for i, name in enumerate(["STEVE", "STEVE", "STEVEN"], 1):
        rows[str(i)] = {
            "sub_id": str(i),
            "committee_id": "C00797670",
            "fec_contributor_id": f"C{i}",
            "fec_entity_type": "IND",
            "contributor_name": "TEST, " + name,
            "contributor_street_1": "10 MAIN ST",
            "contributor_street_2": "",
            "contributor_zip": "123456789",
            "contributor_state": "NY",
            "contributor_employer": "EXAMPLE",
            "contributor_occupation": "ENGINEER",
            "contribution_receipt_date": f"2024-01-0{i}",
            "contribution_receipt_amount": "100.00",
        }
    receipts = [
        dict(
            rows[i],
            sub_id="R" + i,
            committee_id="C" + i,
            contributor_name="TEST, STEVEN",
            entity_type="IND",
            receipt_type="15E",
        )
        for i in ("1", "2")
    ]
    return rows, {"1": "a", "2": "a", "3": "b"}, receipts


def test_independent_transfers() -> None:
    """Require two distinct committees and dates."""
    rows, owners, receipts = _example()
    assert set(aliases.find_links(rows, owners, receipts)) == {("a", "b")}
    assert not aliases.find_links(rows, owners, receipts[:1] * 2)
    rows["2"]["fec_contributor_id"] = receipts[1]["committee_id"] = "C1"
    assert not aliases.find_links(rows, owners, receipts)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("contributor_name", "TEST, STEVEN JR"),
        ("contributor_street_2", "APT 2"),
        ("contributor_zip", "123456788"),
        ("contribution_receipt_amount", "100.01"),
        ("contributor_employer", "OTHER"),
        ("receipt_type", "15"),
    ],
)
def test_reject_mismatch(field: str, value: str) -> None:
    """Reject changed transfer details or incompatible identities."""
    rows, owners, receipts = _example()
    receipts[1][field] = value
    assert not aliases.find_links(rows, owners, receipts)


def test_ambiguity() -> None:
    """Reject duplicate transfers and competing people."""
    rows, owners, receipts = _example()
    assert not aliases.find_links(rows, owners, [*receipts, dict(receipts[0], sub_id="R4")])
    rows["4"] = dict(rows["3"], sub_id="4")
    owners["4"] = "c"
    assert not aliases.find_links(rows, owners, receipts)


@pytest.mark.parametrize("name", ["TEST, STEVE JR", "TEST, STEVE III", "TEST, STEVE MARK"])
def test_family_conflict(name: str) -> None:
    """Check family evidence across every linked source filing."""
    rows, owners, receipts = _example()
    rows["4"] = dict(rows["1"], sub_id="4", fec_contributor_id="", contributor_name=name)
    rows["5"] = dict(rows["3"], sub_id="5", fec_contributor_id="", contributor_name="TEST, STEVEN PAUL")
    owners.update({"4": "a", "5": "b"})
    assert not aliases.find_links(rows, owners, receipts)


def test_single_day() -> None:
    """Different committees cannot substitute for different dates."""
    rows, owners, receipts = _example()
    rows["2"]["contribution_receipt_date"] = receipts[1]["contribution_receipt_date"] = "2024-01-01"
    assert not aliases.find_links(rows, owners, receipts)


def test_occupation_status_cannot_corroborate_alias() -> None:
    """Require specific work beyond matching employment status."""
    rows, owners, receipts = _example()
    for row in rows.values():
        row["contributor_occupation"] = "Self employed"
    assert not aliases.find_links(rows, owners, receipts)
