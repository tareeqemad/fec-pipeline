"""Hard rules of the comparison with main."""

import pandas as pd
import pytest

from fec import changes
from tests import rule_rows


# Return cleaned filings (sub_id, key, name, city, zip, street).
def _cleaned(*filings):
    rows = []
    for sub_id, key, name, city, zip5, street in filings:
        last, first = name.split(", ")
        place = {"contributor_street_1": street, "contributor_city": city, "contributor_zip": zip5}
        rows.append(
            {"sub_id": sub_id, "recipient_committee": "AIPAC", "donor_key": key, "entity_type": "INDIVIDUAL"}
            | {"contributor_first_name": first, "contributor_last_name": last, "contributor_state": "MA"}
            | place
            | {"contributor_employer": "", "previous_employer": "", "employer_status": ""}
            | {"contribution_receipt_amount": "100.0"}
        )
    return changes.add_status_and_name(pd.DataFrame(rows).set_index("sub_id"), set())


def test_a_join_or_split_of_earlier_donors_stops_until_a_reviewed_row_says_why():
    haber_a = ("1", "keyA", "HABER, ROBERT", "BROOKLINE", "02445", "120 SEAVER ST")
    haber_b = ("2", "keyB", "HABER, ROBERT", "WELLESLEY", "02482", "36 RIDGE HILL FARM RD")
    friedman_a = ("3", "keyC", "FRIEDMAN, HOWARD", "BALTIMORE", "21209", "6201 GREEN MEADOW WAY")
    friedman_b = ("4", "keyC", "FRIEDMAN, HOWARD", "PIKESVILLE", "21282", "PO BOX 32196")
    before = _cleaned(haber_a, haber_b, friedman_a, friedman_b)
    after = _cleaned(haber_a, ("2", "keyA", *haber_b[2:]), friedman_a, ("4", "keyF", *friedman_b[2:]))
    report = changes.build_report(before, after, rule_rows.identity_rules())
    assert sorted(report.loc[report["reviewed"].ne("yes"), "kind"]) == ["joined", "split"]
    with pytest.raises(SystemExit):
        changes.stop_on_unreviewed(report)
    merge = {"action": "merge_keys", "sub_id_a": "1", "sub_id_b": "2"}
    apart = {"action": "separate", "name_a": "FRIEDMAN, HOWARD", "name_b": "FRIEDMAN, HOWARD"}
    apart |= {"city_a": "BALTIMORE", "state_a": "MA", "city_b": "PIKESVILLE", "state_b": "MA"}
    reviewed = rule_rows.identity_rules(merge, apart)
    changes.stop_on_unreviewed(changes.build_report(before, after, reviewed))


def test_a_split_is_reviewed_only_when_every_side_is_kept_apart():
    ron = ("1", "1", "EXAMPLE, RON", "CITY", "02116", "1 ELM ST")
    ronald = [(i, i, "EXAMPLE, RONALD", "CITY", "02116", "1 ELM ST") for i in "23"]
    after = _cleaned(ron, *ronald)
    identity = rule_rows.identity_rules({"action": "separate", "name_a": "EXAMPLE, RON", "name_b": "EXAMPLE, RONALD"})
    assert changes.is_split_reviewed(after.groupby("donor_key"), ["1", "2"], identity) == changes.REVIEWED
    assert changes.is_split_reviewed(after.groupby("donor_key"), ["1", "2", "3"], identity) == changes.NOT_REVIEWED


def test_a_filing_the_fec_re_issued_is_not_a_new_place():
    filed = ("keyA", "HABER, JOEL", "CITY", "02116", "1 ELM ST")
    moved = ("keyA", "HABER, JOEL", "CITY", "02999", "9 OAK ST")
    rules = rule_rows.identity_rules()
    same = changes.build_report(_cleaned(("1", *filed)), _cleaned(("2", *filed)), rules)
    assert changes.NEW_PLACE not in set(same["kind"])
    other = changes.build_report(_cleaned(("1", *filed)), _cleaned(("2", *moved)), rules)
    assert changes.NEW_PLACE in set(other["kind"])
