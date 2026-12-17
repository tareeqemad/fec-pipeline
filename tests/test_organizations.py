"""Keep organization names independent and uncertain receipts separate."""

from dataclasses import replace

import pandas as pd
import pytest

from fec import rules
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
