"""Hard rules of matching the golden sample may not hold."""

import pandas as pd
import pytest

from fec.cleaning import reports
from fec.matching import donor_names, joins, keys, proof
from fec.shared import filing_columns, gates
from tests import filings, rule_rows


# Return each filing's donor key and identity status.
def _keys(rows, *identity_rows):
    df = joins.identify_donors(pd.DataFrame(rows), rule_rows.identity_rules(*identity_rows), {})[0]
    return filing_columns.map_donor_keys(df), dict(zip(df["sub_id"], df["identity_status"], strict=True))


# Return the kinds of the identity proposals of these rows.
def _proposal_kinds(rows, *identity_rows):
    return _proposals(rows, *identity_rows)["kind"].tolist()


# Return the identity proposals of these rows.
def _proposals(rows, *identity_rows):
    identity = rule_rows.identity_rules(*identity_rows)
    df, left_apart = joins.identify_donors(pd.DataFrame(rows), identity, {})
    df["identity_status"] = "confirmed"
    return reports.list_identity_proposals(df, left_apart, identity.proposed_merges)


# Return one name filed in two cities of one state.
def _two_cities(street_b="2 OAK ST", zip_b="91436", employer=""):
    return [
        filings.row("601", "QUILLBERG, ROCHELLE", "ENCINO", "CA", "91316", "1 ELM ST", employer),
        filings.row("602", "QUILLBERG, ROCHELLE", "WOODLAND HILLS", "CA", zip_b, street_b, employer),
    ]


def test_one_name_in_one_state_without_proof_stays_two_donors_and_is_listed():
    donor_keys, _ = _keys(_two_cities())
    assert donor_keys["601"] != donor_keys["602"]
    assert _proposal_kinds(_two_cities()) == ["no_shared_proof"]


@pytest.mark.parametrize("shared", [{"street_b": "1 ELM ST"}, {"zip_b": "91316"}, {"employer": "ACME LLP"}])
def test_a_shared_street_zip5_or_employer_joins_two_cities(shared):
    donor_keys, _ = _keys(_two_cities(**shared))
    assert donor_keys["601"] == donor_keys["602"]


def test_one_street_in_two_states_joins_only_with_one_employer():
    places = ("SPRINGFIELD", "IL", "62701"), ("SALEM", "OR", "97301")
    for employers, joined in ((("ACME LLP", "APEX INC"), False), (("ACME LLP", "ACME LLP"), True)):
        rows = [
            filings.row(str(number), "SMITH, JOHN", *place, "1 ELM ST", employer)
            for number, place, employer in zip((721, 722), places, employers, strict=True)
        ]
        donor_keys, _ = _keys(rows)
        assert (donor_keys["721"] == donor_keys["722"]) is joined
        assert _proposal_kinds(rows) == ([] if joined else ["proof_refused"])


def test_a_shared_fact_that_is_not_proof_stays_apart_until_a_reviewed_row_joins_it():
    rows = [
        filings.row("711", "ROSEN, DAVID", "CARMEL", "IN", "46032", "1 ELM ST", "AMI"),
        filings.row("712", "ROSEN, DAVID", "GLENCOE", "IL", "60022", "2 OAK ST", "AMI"),
    ]
    donor_keys, _ = _keys(rows)
    assert donor_keys["711"] != donor_keys["712"]
    assert _proposal_kinds(rows) == ["proof_refused"]
    merge = {"action": "merge_keys", "sub_id_a": "711", "sub_id_b": "712"}
    donor_keys, _ = _keys(rows, merge)
    assert donor_keys["711"] == donor_keys["712"]
    proposed = merge | {"review_status": "proposed", "evidence": "a page", "source": "proposed, not read"}
    donor_keys, _ = _keys(rows, proposed)
    assert donor_keys["711"] != donor_keys["712"]
    assert _proposal_kinds(rows, proposed) == ["proposed_merge"]


def test_two_proposed_rows_for_one_pair_are_listed_once_with_both_reasons():
    rows = [
        filings.row("711", "ROSEN, DAVID", "CARMEL", "IN", "46032", "1 ELM ST"),
        filings.row("712", "ROSEN, DAVID", "GLENCOE", "IL", "60022", "2 OAK ST"),
        filings.row("713", "ROSEN, DAVID", "GLENCOE", "IL", "60022", "2 OAK ST"),
    ]
    proposed = {"action": "merge_keys", "sub_id_a": "711", "review_status": "proposed"}
    reasons = ({"sub_id_b": "712", "evidence": "a page"}, {"sub_id_b": "713", "evidence": "a gift"})
    listed = _proposals(rows, *(proposed | reason for reason in reasons))
    assert listed["evidence"].tolist() == ["a page || a gift"]


@pytest.mark.parametrize(
    ("surname", "street", "zip5", "employer", "candidate"),
    [
        ("EXAMPLER", "2 OAK ST", "94105", "", False),
        ("EXAMPLER", "2 OAK ST", "94106", "ACME LLP", False),
        ("EXAMPLER", "2 OAK ST", "94105", "ACME LLP", False),
        ("EXAMPLER", "1 ELM ST", "94106", "", False),
        ("EXAMPLE GREEN", "2 OAK ST", "94105", "ACME LLP", False),
        ("EXAMPLE GREEN", "1 ELM ST", "94106", "", True),
    ],
)
def test_a_surname_letters_apart_is_no_candidate(surname, street, zip5, employer, candidate):
    rows = [
        filings.row("1", "EXAMPLE, LEE", "CITY", "CA", "94105", "1 ELM ST"),
        filings.row("2", f"{surname}, LEE", "CITY", "CA", zip5, street, employer),
    ]
    profiles, ids = proof.build_profiles(pd.DataFrame(rows))
    assert joins.find_candidate_pairs(profiles) == ({tuple(sorted(ids))} if candidate else set())


def test_one_zip5_with_two_first_names_at_two_streets_is_no_proof():
    rows = [
        filings.row("751", "GREGORY, RON", "PALM DESERT", "CA", "92260", "1 PINYON ST", ""),
        filings.row("752", "GREGORY, RONALD", "PALM DESERT", "CA", "92260", "2 ALESSANDRO DR"),
    ]
    donor_keys, _ = _keys(rows)
    assert donor_keys["751"] != donor_keys["752"]


def test_two_different_middle_initials_at_one_employer_in_one_state_stay_two_donors():
    rows = [
        filings.row("721", "COHEN, DAVID A", "CARMEL", "IN", "46032", "1 ELM ST", "AMI"),
        filings.row("722", "COHEN, DAVID S", "INDIANAPOLIS", "IN", "46240", "2 OAK ST", "AMI"),
    ]
    donor_keys, _ = _keys(rows)
    assert donor_keys["721"] != donor_keys["722"]


@pytest.mark.parametrize(("left", "right"), [("A", "S"), ("ALAN", "ARTHUR")])
def test_missing_middle_cannot_connect_conflicting_names(left, right):
    rows = [
        filings.row("1", f"EXAMPLE, LEE {left}", "CITY", "CA", "94105", "1 ELM ST"),
        filings.row("2", "EXAMPLE, LEE", "CITY", "CA", "94105", "1 ELM ST"),
        filings.row("3", f"EXAMPLE, LEE {right}", "CITY", "CA", "94105", "1 ELM ST"),
    ]
    one = {"action": "merge_keys", "sub_id_a": "1", "sub_id_b": "2"}
    two = one | {"sub_id_a": "3"}
    for order in (rows, rows[::-1]):
        df, pending = joins.identify_donors(pd.DataFrame(order), rule_rows.identity_rules(), {})
        assert df["donor_key"].nunique() == 3 and df["identity_status"].eq("confirmed").all()
        assert [pair[2:] for pair in pending] == [("proof_not_joined", "indirect middle-name conflict")] * 2
        partial, _ = _keys(order, one)
        assert partial["1"] == partial["2"] != partial["3"]
        assert len(set(_keys(order, one, two)[0].values())) == 1
        assert not _proposal_kinds(order, one, two)
    held = {"action": "hold", "sub_id": "2", "group": "held"}
    assert len(set(_keys(rows, one, two, held)[0].values())) == 3
    assert len(set(_keys(rows[::2], one, two)[0].values())) == 2


def test_weaker_proof_cannot_override_a_middle_in_a_stronger_group():
    rows = [
        filings.row("1", "EXAMPLE, LEE A", "CITY", "CA", "94105", "1 ELM ST", ""),
        filings.row("2", "EXAMPLE, LEE", "CITY", "CA", "94105", "1 ELM ST"),
        filings.row("3", "EXAMPLE, LEE S", "CITY", "CA", "94107", "2 OAK ST"),
        *_two_cities(street_b="1 ELM ST"),
    ]
    assigned, _ = _keys(rows)
    assert assigned["1"] == assigned["2"] != assigned["3"]
    assert assigned["601"] == assigned["602"]


@pytest.mark.parametrize("guard", ["suffix", "separation"])
def test_equal_street_links_cannot_bridge_a_conflict(guard):
    rows = [
        filings.row(i, "EXAMPLE, LEE", "CITY", "CA", zip5, "1 ELM ST")
        for i, zip5 in zip("123", ["94105", "94106", "94107"], strict=True)
    ]
    rules = []
    if guard == "suffix":
        rows[0]["_generational_suffix"] = "JR"
        rows[2]["_generational_suffix"] = "SR"
        reason = "conflicting generation suffixes"
    else:
        rule = {"action": "separate", "zip_a": "94105", "zip_b": "94107"}
        for side in "ab":
            rule.update({f"name_{side}": "EXAMPLE, LEE", f"city_{side}": "CITY", f"state_{side}": "CA"})
        rules.append(rule)
        reason = "reviewed separation"
    for order in (rows, rows[::-1]):
        df, pending = joins.identify_donors(pd.DataFrame(order), rule_rows.identity_rules(*rules), {})
        assert df["donor_key"].nunique() == 3
        assert [pair[2:] for pair in pending] == [("proof_not_joined", reason)] * 2


@pytest.mark.parametrize("fresh", [["old", "a"], ["old", "a", "a"]])
def test_a_split_cannot_reuse_the_retained_key_twice(fresh):
    for order in (fresh, fresh[::-1]):
        filings = pd.Series(range(len(order)))
        assigned, lost = keys.keep_earlier_keys(pd.Series(order), filings, dict.fromkeys(filings, "old"))
        assert not lost
        assert assigned.tolist() == ["old" if new == "a" else keys.build_group_key("split|old") for new in order]


def test_a_father_and_son_of_one_name_at_one_house_stay_two_donors():
    father = filings.row("731", "KATZEL, MARVIN", "SKOKIE", "IL", "60076", "1 ELM ST") | {"_generational_suffix": "SR"}
    son = filings.row("732", "KATZEL, MARVIN", "SKOKIE", "IL", "60076", "1 ELM ST") | {"_generational_suffix": "JR"}
    donor_keys, _ = _keys([father, son])
    assert donor_keys["731"] != donor_keys["732"]
    with pytest.raises(ValueError, match="JR/SR"):
        _keys([father, son], {"action": "merge_keys", "sub_id_a": "731", "sub_id_b": "732"})


@pytest.mark.parametrize("reverse", [False, True])
def test_a_separate_row_keeps_two_people_apart_in_either_row_order(reverse):
    rows = [
        filings.row("721", "ZARNOW, LEE", "NEWTON", "MA", "02459", "1 ELM ST"),
        filings.row("722", "ZARNOW, LEE", "NEWTON CENTER", "MA", "02459", "1 ELM ST"),
        filings.row("723", "ZARNOW, LEE", "BOSTON", "MA", "02116", "9 PARK ST"),
    ]
    if reverse:
        rows.reverse()
    donor_keys, _ = _keys(rows)
    assert donor_keys["721"] == donor_keys["722"] == donor_keys["723"]
    places = {"city_a": "NEWTON CENTER", "state_a": "MA", "city_b": "BOSTON", "state_b": "MA"}
    separate = {"action": "separate", "name_a": "ZARNOW, LEE", "name_b": "ZARNOW, LEE"} | places
    donor_keys, _ = _keys(rows, separate)
    assert donor_keys["721"] == donor_keys["722"] != donor_keys["723"]


@pytest.mark.parametrize(
    ("first", "other", "state", "zip5", "street"),
    [
        ("RON", "RONALD", "CA", "94105", "2 OAK ST"),
        ("RON", "RON", "CA", "94105", "1 ELM ST"),
        ("RON", "R", "NY", "10001", "1 ELM ST"),
        ("RONALD", "RON", "NY", "10001", "PO BOX 2"),
    ],
)
def test_reviewed_split_preserves_both_donors_and_their_keys(first, other, state, zip5, street):
    rows = [
        filings.row("1", f"EXAMPLE, {first}", "CITY", "NY", "10001", "1 ELM ST"),
        filings.row("2", f"EXAMPLE, {first}", "CITY", "NY", "10001", "1 ELM ST"),
        filings.row("3", f"EXAMPLE, {other}", "CITY", state, zip5, street),
    ]
    separate = {"action": "separate"}
    for side, row in (("a", rows[0]), ("b", rows[2])):
        for field in ("name", "city", "state", "zip"):
            separate[f"{field}_{side}"] = row[f"contributor_{field}"]
    identity = rule_rows.identity_rules(separate)
    split, _ = joins.identify_donors(pd.DataFrame(rows), identity, dict.fromkeys("123", "original"))
    assert split["identity_status"].eq("confirmed").all()
    assigned = filing_columns.map_donor_keys(split)
    assert assigned["1"] == assigned["2"] == "original" != assigned["3"]
    repeated, _ = joins.identify_donors(pd.DataFrame(rows[::-1]), identity, assigned)
    assert filing_columns.map_donor_keys(repeated) == assigned


def test_a_held_filing_counts_toward_nobody():
    rows = [filings.row(sub_id, "GOLDSTEIN, RICHARD", "BOCA RATON", "FL", "33432", "9 OTHER ST") for sub_id in "123"]
    donor_keys, status = _keys(rows, {"action": "hold", "sub_id": "3", "group": "GOLDSTEIN, RICHARD | left_apart"})
    assert donor_keys["1"] == donor_keys["2"] != donor_keys["3"]
    assert status == {"1": "confirmed", "2": "confirmed", "3": "held"}


def test_separation_check_compares_places_only_within_each_donor():
    filings = pd.DataFrame(_two_cities(), index=[8, 3])
    separate = {"action": "separate", "name_a": "QUILLBERG, ROCHELLE", "name_b": "QUILLBERG, ROCHELLE"}
    rules = rule_rows.identity_rules(separate)
    keys.check_donors(filings.assign(donor_key=["A", "B"]), rules)
    with pytest.raises(ValueError, match="separation pair under A"):
        keys.check_donors(filings.assign(donor_key="A"), rules)


def test_a_hold_group_takes_its_latest_filings_name_and_two_names_break_a_gate():
    df = pd.DataFrame(
        {
            "sub_id": ["1", "2", "3"],
            "donor_key": ["a", "b", "b"],
            "identity_status": ["confirmed", "held", "held"],
            "contribution_receipt_date": pd.to_datetime(["2026-01-01", "2026-03-01", "2026-02-01"]),
            "contributor_first_name": ["JO", "JAN", "JANE"],
            "contributor_last_name": ["DOE", "DOE", "DOE"],
            "contributor_name": ["DOE, JO", "DOE, JAN", "DOE, JANE"],
        }
    )
    two_names = dict(gates.CHECKS)["every donor is shown under one name"]
    assert two_names(df).tolist() == [False, True, True]
    donor_names.name_hold_groups(df)
    assert df["contributor_name"].tolist() == ["DOE, JO", "DOE, JAN", "DOE, JAN"]
    assert not two_names(df).any()


@pytest.mark.parametrize("firsts", [["SAM J", "SAM K"], ["SAM K", "SAM J"]])
def test_equally_frequent_name_spellings_show_the_first_in_alphabetical_order(firsts):
    assert donor_names.choose_donor_name(["SMITH", "SMITH"], firsts) == ("SMITH", "SAM J", "")


# FRANCIS and FRANCES at one street are two donors.
def test_a_man_and_a_woman_one_letter_apart_at_one_house_stay_two_people():
    rows = [
        filings.row("1", "SMITH, FRANCIS", "BOSTON", "MA", "02110", "1 MAIN ST"),
        filings.row("2", "SMITH, FRANCES", "BOSTON", "MA", "02110", "1 MAIN ST"),
    ]
    df = joins.identify_donors(pd.DataFrame(rows), rule_rows.identity_rules(), {})[0]
    assert df["donor_key"].nunique() == 2


# A donor_name row does not hide a second first name.
def test_a_reviewed_name_still_shows_another_first_name():
    df = pd.DataFrame(
        {
            "sub_id": ["1", "2", "3"],
            "entity_type": "INDIVIDUAL",
            "contributor_last_name": "JONES",
            "contributor_first_name": ["JESSE", "JESSE", "MARGARET"],
            "contributor_name": ["JONES, JESSE", "JONES, JESSE", "JONES, MARGARET"],
        }
    )
    donor_names.name_donors(df, pd.Series("k", index=df.index), {"1": "JONES, JESSE"})
    assert set(df["contributor_first_name"]) == {"JESSE"}
    assert "MARGARET" in df.loc[0, "_first_name_forms"]


def test_standalone_filing_overrides_address_hold_without_releasing_neighbors():
    rows = [filings.row(i, "DOE, JO", "BOSTON", "MA", "02110", "1 MAIN ST") for i in "1234"]
    address = {"action": "hold_address", "name_a": "DOE, JO", "street_a": "1 MAIN ST", "zip_a": "02110", "group": "G"}
    solo = {"action": "standalone", "sub_id": "1", "group": "A"}
    rules = [address, solo, solo | {"sub_id": "2"}, solo | {"sub_id": "3", "group": "B"}]
    assigned, status = _keys(rows, *rules)
    assert assigned["1"] == assigned["2"]
    assert len(set(assigned.values())) == 3
    assert status == {"1": "confirmed", "2": "confirmed", "3": "confirmed", "4": "held"}
    assert _keys(rows[::-1], *rules) == (assigned, status)
    with pytest.raises(ValueError, match="one decision"):
        _keys(rows, solo, {"action": "hold", "sub_id": "1", "group": "A"})
