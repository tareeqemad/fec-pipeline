"""Guard household boundaries even when relatives work together."""

from itertools import permutations

import pytest

from tests import test_hard_rules


def _filing(sid, unit, first="JAMIE", street="1 MAIN ST"):
    """Build a same-employer filing."""
    row = test_hard_rules._row(sid, f"DOE, {first}", "BOSTON", "MA", "02110", street, "ACME LLP")
    return row | {"contributor_street_2": unit}


@pytest.mark.parametrize("first", ["JAMIE", "JAMIE A"])
@pytest.mark.parametrize("bridge", [False, True])
def test_shared_employer_cannot_override_conflicting_apartments(first, bridge):
    rows = [_filing("1", "APT 1", first), _filing("2", "APT 2")]
    if bridge:
        rows.append(_filing("3", None))
    for ordered in permutations(rows):
        assigned, _ = test_hard_rules._keys(list(ordered))
        assert assigned["1"] != assigned["2"]


def test_conflicting_middle_initials_stay_separate_even_in_one_apartment():
    rows = [_filing("1", "APT 1", "JAMIE A"), _filing("2", "APT 1", "JAMIE B")]
    for ordered in (rows, rows[::-1]):
        assigned, _ = test_hard_rules._keys(ordered)
        assert assigned["1"] != assigned["2"]


@pytest.mark.parametrize(
    ("street", "unit"),
    [("1 MAIN ST", "APT 1"), ("1 MAIN ST", None), ("8 OAK ST", "APT 2")],
)
def test_repeated_donor_without_conflicting_units_at_one_building(street, unit):
    rows = [_filing("1", "APT 1", "JAMIE A"), _filing("2", unit, street=street)]
    for ordered in (rows, rows[::-1]):
        assigned, _ = test_hard_rules._keys(ordered)
        assert assigned["1"] == assigned["2"]


def test_exact_unit_evidence_survives_an_unrelated_conflict():
    rows = [_filing("1", "APT 1"), _filing("2", "APT 1", "JAMIE A"), _filing("3", "APT 2")]
    for ordered in permutations(rows):
        assigned, _ = test_hard_rules._keys(list(ordered))
        assert assigned["1"] == assigned["2"] != assigned["3"]


def test_manual_chain_cannot_bypass_known_conflicting_units():
    rows = [_filing("1", "APT 1"), _filing("2", None), _filing("3", "APT 2")]
    links = [{"action": "merge_keys", "sub_id_a": a, "sub_id_b": b} for a, b in [("1", "2"), ("2", "3")]]
    for ordered in permutations(links):
        assigned, _ = test_hard_rules._keys(rows, *ordered)
        assert len(set(assigned.values())) == 3


@pytest.mark.parametrize("bridge", [True, False])
@pytest.mark.parametrize("generation", [True, False])
def test_reviewed_links_cannot_bridge_generation_or_middle_conflicts(bridge, generation):
    rows = [
        _filing("1", "APT 1", "JAMIE A"),
        _filing("2", "APT 2", street="8 OAK ST"),
        _filing("3", "APT 3", "JAMIE B", street="9 FIRST ST"),
    ]
    if generation:
        rows[0]["_generational_suffix"] = "JR"
        rows[2] = _filing("3", "APT 3", street="9 FIRST ST")
    for row in rows:
        row["_company"] = None
        row["contributor_employer"] = None
    pairs = [("1", "2"), ("2", "3")] if bridge else [("1", "3")]
    links = [{"action": "merge_keys", "sub_id_a": a, "sub_id_b": b} for a, b in pairs]
    for ordered in permutations(links):
        assigned, _ = test_hard_rules._keys(rows, *ordered)
        assert assigned["1"] != assigned["3"]


@pytest.mark.parametrize(
    ("unit", "repeated"),
    [("APT 1", "# 1 APT 1"), ("APT 3L", "APT 3L # 3L"), ("FL 4", "FL 4 # 4")],
)
def test_repeated_unit_needs_review_and_corroboration(unit, repeated):
    rows = [_filing("1", unit), _filing("2", repeated)]
    link = {"action": "merge_keys", "sub_id_a": "1", "sub_id_b": "2"}
    for ordered in permutations(rows):
        assigned, _ = test_hard_rules._keys(list(ordered))
        assert assigned["1"] != assigned["2"]
        assigned, _ = test_hard_rules._keys(list(ordered), link)
        assert assigned["1"] == assigned["2"]
    for change in [
        {"_company": "", "contributor_employer": ""},
        {"contributor_zip": "02111"},
        {"contributor_name": "DOE, JAMIE A"},
    ]:
        assigned, _ = test_hard_rules._keys([rows[0], rows[1] | change], link)
        assert assigned["1"] != assigned["2"]


@pytest.mark.parametrize("other", ["APT 1 # 11", "# 11", "FL 1 # 1", "APT 1 # 1A"])
def test_review_cannot_infer_a_repeated_unit(other):
    link = {"action": "merge_keys", "sub_id_a": "1", "sub_id_b": "2"}
    assigned, _ = test_hard_rules._keys([_filing("1", "APT 1"), _filing("2", other)], link)
    assert assigned["1"] != assigned["2"]


def test_repeated_unit_cannot_bridge_a_third_apartment():
    rows = [_filing("1", "APT 1"), _filing("2", "# 1 APT 1"), _filing("3", "APT 11")]
    links = [{"action": "merge_keys", "sub_id_a": a, "sub_id_b": b} for a, b in [("1", "2"), ("2", "3")]]
    assigned, _ = test_hard_rules._keys(rows, *links)
    assert len(set(assigned.values())) == 3
