"""Keep organization names independent and uncertain receipts separate."""

from dataclasses import replace

import pandas as pd
import pytest

from fec import paths, rules
from fec.clean import names, organizations, pipeline
from fec.database import load
from tests.fixtures import build_golden


def _firms(*labels):
    """Build organization filings with equal addresses."""
    sample, _ = build_golden.read_sample()
    raw = pd.concat([sample.iloc[:1]] * len(labels), ignore_index=True)
    raw["sub_id"] = [str(n) for n in range(len(labels))]
    raw["fec_entity_type"] = "ORG"
    raw["contributor_name"] = list(labels)
    raw["contributor_street_1"] = "10 MAIN ST"
    raw["contributor_street_2"] = ""
    raw["contributor_zip"] = "10024"
    raw["contributor_city"] = "NEW YORK"
    raw["contributor_state"] = "NY"
    return raw


def test_employer_alias_cannot_rename_an_organization():
    raw = _firms("RMS INVESTMENT GROUP LLC", "RMS INVESTMENT GROUP, L.L.C.", "DELTA ENTERPRISE CORP")
    names.read_names(raw, names.NameRules())
    assert raw["contributor_last_name"].tolist() == ["RMS INVESTMENT GROUP LLC"] * 2 + ["DELTA ENTERPRISE CORP"]
    assert organizations.review(raw, set()).empty


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("contributor_street_1", "20 MAIN ST"),
        ("contributor_street_2", "APT 2"),
        ("contributor_state", "NJ"),
        ("contributor_zip", "10025"),
        ("contributor_name", "EXAMPLE"),
        ("contributor_name", "EXAMPLE INC"),
        ("contributor_name", "EX AMPLE LLC"),
    ],
)
def test_conflicting_evidence_holds_each_filing(field, value):
    raw = _firms("EXAMPLE LLC", "EXAMPLE LLC")
    raw.loc[1, field] = value
    pending = organizations.review(raw, set())
    assert set(pending["sub_id"]) == {"0", "1"}
    assert set(organizations.review(raw.iloc[::-1], set())["sub_id"]) == {"0", "1"}


def test_shared_address_and_different_names_do_not_link():
    raw = _firms("EXAMPLE LLC", "EXAMPLE LLC", "OTHER LLC")
    raw["contribution_receipt_amount"] = [10.23, -20.50, 500.00]
    reviewed = rules.read_rules()
    cleaned, _ = pipeline.clean(raw, reviewed, {})
    assert cleaned["identity_status"].eq("confirmed").all()
    assert cleaned.at[0, "donor_key"] == cleaned.at[1, "donor_key"] != cleaned.at[2, "donor_key"]
    raw.at[1, "contributor_street_1"] = "20 MAIN ST"
    held, _ = pipeline.clean(raw, reviewed, {})
    assert held["identity_status"].tolist() == ["held", "held", "confirmed"]
    assert held["donor_key"].nunique() == 3
    assert held["contribution_receipt_amount"].tolist() == raw["contribution_receipt_amount"].tolist()
    pending = organizations.review(raw, set())
    load.check_organization_holds(held, pending)
    held.at[0, "donor_key"] = held.at[1, "donor_key"]
    with pytest.raises(ValueError, match="changed identity"):
        load.check_organization_holds(held, pending)


def test_type_decision_is_scoped_to_one_receipt():
    raw = _firms("TRUST, DAVID", "TRUST, DAVID")
    raw["fec_entity_type"] = "IND"
    raw["contributor_first_name"] = "DAVID"
    raw["contributor_last_name"] = "TRUST"
    decision = names.NameRules(by_sub_id={"0": names.NameRule("TRUST, DAVID", "ORGANIZATION")})
    cleaned, _ = pipeline.clean(raw, replace(rules.read_rules(), contributor_names=decision), {})
    assert cleaned["entity_type"].tolist() == ["ORGANIZATION", "INDIVIDUAL"]
    assert cleaned["identity_status"].tolist() == ["held", "confirmed"]
    with pytest.raises(ValueError, match="sub_id"):
        names.build_name_rules(
            [
                {
                    "action": "name_fix",
                    "name_a": "TRUST, DAVID",
                    "sub_id": "",
                    "entity_type": "ORGANIZATION",
                    "where": "test",
                }
            ]
        )


def _reviewed_sample(monkeypatch, tmp_path):
    """Approve two of three matching receipts."""

    raw = _firms("EXAMPLE LLC", "EXAMPLE LLC", "EXAMPLE LLC")
    raw["fec_contributor_id"] = ""
    raw["contribution_receipt_amount"] = [100.0, 125.0, 150.0]
    raw["transaction_id"] = ["a", "b", "c"]
    path = tmp_path / "organization_receipts.csv"
    fields = pd.read_csv(paths.ORGANIZATION_RECEIPTS, nrows=0).columns
    raw.iloc[:2].assign(group="example")[fields].to_csv(path, index=False)
    monkeypatch.setattr(paths, "ORGANIZATION_RECEIPTS", path)
    return raw


def test_reviewed_subset_does_not_admit_new_receipts(monkeypatch, tmp_path):
    raw = _reviewed_sample(monkeypatch, tmp_path)
    pending, approved = organizations.resolve(raw, set())
    assert pending["sub_id"].tolist() == ["2"]
    assert set(approved) == {"0", "1"}
    assert approved["0"] == approved["1"]
    raw.loc[2, "contributor_street_2"] = "SUITE 3"
    cleaned, _ = pipeline.clean(raw, rules.read_rules(), {})
    assert cleaned["identity_status"].tolist() == ["confirmed", "confirmed", "held"]
    assert cleaned["contribution_receipt_amount"].tolist() == [100, 125, 150]
    organizations.check_approved(cleaned, approved)
    load.check_organization_holds(cleaned, organizations.review(raw, set()))
    cleaned.loc[2, "donor_key"] = approved["0"]
    with pytest.raises(ValueError, match="membership"):
        organizations.check_approved(cleaned, approved)


@pytest.mark.parametrize(
    "field,value",
    [
        ("contributor_street_2", "SUITE 4"),
        ("contributor_name", "OTHER LLC"),
        ("committee_id", "C12345678"),
        ("contribution_receipt_amount", 100.01),
        ("fec_contributor_id", "C11111111"),
        ("transaction_id", "changed"),
    ],
)
def test_changed_filing_suspends_entire_approval(monkeypatch, tmp_path, field, value):
    raw = _reviewed_sample(monkeypatch, tmp_path)
    raw.loc[0, field] = value
    pending, approved = organizations.resolve(raw.iloc[::-1], set())
    assert not approved
    assert set(pending["sub_id"]) == {"0", "1", "2"}


def test_amendment_cannot_inherit_an_organization_approval(monkeypatch, tmp_path):
    raw = _reviewed_sample(monkeypatch, tmp_path)
    raw.loc[0, "sub_id"] = "replacement"
    pending, approved = organizations.resolve(raw, set())
    assert not approved
    assert len(pending) == 3


def test_type_change_requires_new_organization_review(monkeypatch, tmp_path):
    raw = _reviewed_sample(monkeypatch, tmp_path)
    raw.loc[0, "fec_entity_type"] = "IND"
    with pytest.raises(ValueError, match="reclassified"):
        organizations.resolve(raw, set())


def test_conflicting_reviewed_sites_rejected(monkeypatch, tmp_path):

    raw = _reviewed_sample(monkeypatch, tmp_path)
    entries = pd.read_csv(paths.ORGANIZATION_RECEIPTS, dtype=str, keep_default_na=False)
    entries.loc[1, "contributor_street_2"] = "APT 4"
    entries.to_csv(paths.ORGANIZATION_RECEIPTS, index=False)
    with pytest.raises(ValueError, match="Inconsistent"):
        organizations.resolve(raw, set())
