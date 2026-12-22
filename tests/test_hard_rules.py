"""The owner's hard rules the golden sample may not hold."""

import csv
from decimal import Decimal
from unittest.mock import ANY, Mock

import pandas as pd
import pytest

from fec import changes, loader, pull
from fec.cleaning import addresses, companies, reports, work
from fec.database import tables
from fec.geocoding import services
from fec.matching import donor_names, joins, keys, proof
from fec.shared import common, gates, paths
from tests import rule_rows


# Return one filing of a person, named LAST, FIRST.
def _row(sub_id, name, city, state, zip5, street, employer="ACME LLP"):
    last, first = name.split(", ")
    return {
        "sub_id": sub_id,
        "transaction_id": f"T{sub_id}",
        "two_year_transaction_period": 2024,
        "recipient_committee": "AIPAC",
        "entity_type": "INDIVIDUAL",
        "contributor_name": name,
        "contributor_first_name": first,
        "contributor_last_name": last,
        "contributor_street_1": street,
        "contributor_street_2": None,
        "contributor_city": city,
        "contributor_state": state,
        "contributor_zip": zip5,
        "contributor_employer": employer,
        "_company": employer,
        "contributor_occupation": "ATTORNEY",
        "occupation_category": "LEGAL",
        "contribution_receipt_date": pd.Timestamp("2024-03-05"),
        "contribution_receipt_amount": 100.0,
        "_generational_suffix": "",
    }


# Return each filing's donor key and identity status.
def _keys(rows, *identity_rows):
    df = joins.identify_donors(pd.DataFrame(rows), rule_rows.identity_rules(*identity_rows), {})[0]
    return common.map_donor_keys(df), dict(zip(df["sub_id"], df["identity_status"], strict=True))


# Return the kinds of the identity proposals of these rows.
def _proposal_kinds(rows, *identity_rows):
    return _proposals(rows, *identity_rows)["kind"].tolist()


# Return the identity proposals of these rows.
def _proposals(rows, *identity_rows):
    identity = rule_rows.identity_rules(*identity_rows)
    df, left_apart = joins.identify_donors(pd.DataFrame(rows), identity, {})
    df["identity_status"] = "confirmed"
    return reports.list_identity_proposals(df, left_apart, {}, identity.proposed_merges)


# Return one name filed in two cities of one state.
def _two_cities(street_b="2 OAK ST", zip_b="91436", employer=None):
    return [
        _row("601", "QUILLBERG, ROCHELLE", "ENCINO", "CA", "91316", "1 ELM ST", employer),
        _row("602", "QUILLBERG, ROCHELLE", "WOODLAND HILLS", "CA", zip_b, street_b, employer),
    ]


def test_one_name_in_one_state_without_proof_stays_two_donors_and_is_listed():
    donor_keys, _ = _keys(_two_cities())
    assert donor_keys["601"] != donor_keys["602"]
    assert _proposal_kinds(_two_cities()) == ["no_shared_proof"]


@pytest.mark.parametrize("shared", [{"street_b": "1 ELM ST"}, {"zip_b": "91316"}, {"employer": "ACME LLP"}])
def test_a_shared_street_zip5_or_employer_joins_two_cities(shared):
    donor_keys, _ = _keys(_two_cities(**shared))
    assert donor_keys["601"] == donor_keys["602"]


def test_a_shared_fact_that_is_not_proof_stays_apart_until_a_reviewed_row_joins_it():
    rows = [
        _row("711", "ROSEN, DAVID", "CARMEL", "IN", "46032", "1 ELM ST", "AMI"),
        _row("712", "ROSEN, DAVID", "GLENCOE", "IL", "60022", "2 OAK ST", "AMI"),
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
        _row("711", "ROSEN, DAVID", "CARMEL", "IN", "46032", "1 ELM ST"),
        _row("712", "ROSEN, DAVID", "GLENCOE", "IL", "60022", "2 OAK ST"),
        _row("713", "ROSEN, DAVID", "GLENCOE", "IL", "60022", "2 OAK ST"),
    ]
    proposed = {"action": "merge_keys", "sub_id_a": "711", "review_status": "proposed"}
    reasons = ({"sub_id_b": "712", "evidence": "a page"}, {"sub_id_b": "713", "evidence": "a gift"})
    listed = _proposals(rows, *(proposed | reason for reason in reasons))
    assert listed["evidence"].tolist() == ["a page || a gift"]


@pytest.mark.parametrize(
    ("surname", "street", "zip5", "employer", "candidate"),
    [
        ("EXAMPLER", "2 OAK ST", "94105", None, False),
        ("EXAMPLER", "2 OAK ST", "94106", "ACME LLP", False),
        ("EXAMPLER", "2 OAK ST", "94105", "ACME LLP", False),
        ("EXAMPLER", "1 ELM ST", "94106", None, False),
        ("EXAMPLE GREEN", "2 OAK ST", "94105", "ACME LLP", False),
        ("EXAMPLE GREEN", "1 ELM ST", "94106", None, True),
    ],
)
def test_a_surname_letters_apart_is_no_candidate(surname, street, zip5, employer, candidate):
    rows = [
        _row("1", "EXAMPLE, LEE", "CITY", "CA", "94105", "1 ELM ST"),
        _row("2", f"{surname}, LEE", "CITY", "CA", zip5, street, employer),
    ]
    profiles, ids = proof.build_profiles(pd.DataFrame(rows))
    assert joins.find_candidate_pairs(profiles) == ({tuple(sorted(ids))} if candidate else set())


def test_one_zip5_with_two_first_names_at_two_streets_is_no_proof():
    rows = [
        _row("751", "GREGORY, RON", "PALM DESERT", "CA", "92260", "1 PINYON ST", None),
        _row("752", "GREGORY, RONALD", "PALM DESERT", "CA", "92260", "2 ALESSANDRO DR"),
    ]
    donor_keys, _ = _keys(rows)
    assert donor_keys["751"] != donor_keys["752"]


def test_two_different_middle_initials_at_one_employer_in_one_state_stay_two_donors():
    rows = [
        _row("721", "COHEN, DAVID A", "CARMEL", "IN", "46032", "1 ELM ST", "AMI"),
        _row("722", "COHEN, DAVID S", "INDIANAPOLIS", "IN", "46240", "2 OAK ST", "AMI"),
    ]
    donor_keys, _ = _keys(rows)
    assert donor_keys["721"] != donor_keys["722"]


@pytest.mark.parametrize(("left", "right"), [("A", "S"), ("ALAN", "ARTHUR")])
def test_missing_middle_cannot_connect_conflicting_names(left, right):
    rows = [
        _row("1", f"EXAMPLE, LEE {left}", "CITY", "CA", "94105", "1 ELM ST"),
        _row("2", "EXAMPLE, LEE", "CITY", "CA", "94105", "1 ELM ST"),
        _row("3", f"EXAMPLE, LEE {right}", "CITY", "CA", "94105", "1 ELM ST"),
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
        _row("1", "EXAMPLE, LEE A", "CITY", "CA", "94105", "1 ELM ST", None),
        _row("2", "EXAMPLE, LEE", "CITY", "CA", "94105", "1 ELM ST"),
        _row("3", "EXAMPLE, LEE S", "CITY", "CA", "94107", "2 OAK ST"),
        *_two_cities(street_b="1 ELM ST"),
    ]
    assigned, _ = _keys(rows)
    assert assigned["1"] == assigned["2"] != assigned["3"]
    assert assigned["601"] == assigned["602"]


@pytest.mark.parametrize("guard", ["suffix", "separation"])
def test_equal_street_links_cannot_bridge_a_conflict(guard):
    rows = [
        _row(i, "EXAMPLE, LEE", "CITY", "CA", zip5, "1 ELM ST")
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
    father = _row("731", "KATZEL, MARVIN", "SKOKIE", "IL", "60076", "1 ELM ST") | {"_generational_suffix": "SR"}
    son = _row("732", "KATZEL, MARVIN", "SKOKIE", "IL", "60076", "1 ELM ST") | {"_generational_suffix": "JR"}
    donor_keys, _ = _keys([father, son])
    assert donor_keys["731"] != donor_keys["732"]
    with pytest.raises(ValueError, match="JR/SR"):
        _keys([father, son], {"action": "merge_keys", "sub_id_a": "731", "sub_id_b": "732"})


@pytest.mark.parametrize("reverse", [False, True])
def test_a_separate_row_keeps_two_people_apart_in_either_row_order(reverse):
    rows = [
        _row("721", "ZARNOW, LEE", "NEWTON", "MA", "02459", "1 ELM ST"),
        _row("722", "ZARNOW, LEE", "NEWTON CENTER", "MA", "02459", "1 ELM ST"),
        _row("723", "ZARNOW, LEE", "BOSTON", "MA", "02116", "9 PARK ST"),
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
        _row("1", f"EXAMPLE, {first}", "CITY", "NY", "10001", "1 ELM ST"),
        _row("2", f"EXAMPLE, {first}", "CITY", "NY", "10001", "1 ELM ST"),
        _row("3", f"EXAMPLE, {other}", "CITY", state, zip5, street),
    ]
    separate = {"action": "separate"}
    for side, row in (("a", rows[0]), ("b", rows[2])):
        for field in ("name", "city", "state", "zip"):
            separate[f"{field}_{side}"] = row[f"contributor_{field}"]
    identity = rule_rows.identity_rules(separate)
    split, _ = joins.identify_donors(pd.DataFrame(rows), identity, dict.fromkeys("123", "original"))
    assert split["identity_status"].eq("confirmed").all()
    assigned = common.map_donor_keys(split)
    assert assigned["1"] == assigned["2"] == "original" != assigned["3"]
    repeated, _ = joins.identify_donors(pd.DataFrame(rows[::-1]), identity, assigned)
    assert common.map_donor_keys(repeated) == assigned


def test_a_held_filing_counts_toward_nobody():
    rows = [_row(sub_id, "GOLDSTEIN, RICHARD", "BOCA RATON", "FL", "33432", "9 OTHER ST") for sub_id in "123"]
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


def test_address_fixes_match_original_streets_and_explicit_filings():
    filings = pd.DataFrame(_two_cities(), index=[7, 0])
    fix = {"action": "fix", "match_state": "CA", "match_zip": "91316", "source": "test"}
    first = fix | {"match_street": "1 ELM ST", "street": "3 ELM ST"}
    later = fix | {"match_street": "3 ELM ST", "street": "5 ELM ST"}
    moved = fix | {"match_street": "9 OAK ST", "match_sub_id": "602", "street": "4 OAK ST"}
    rows = rule_rows.rule_rows("address_rules.csv", first, later, moved)
    addresses.apply_address_rules(filings, addresses.build_address_fixes(rows))
    assert filings["contributor_street_1"].tolist() == ["3 ELM ST", "4 OAK ST"]
    conflict = first | {"match_sub_id": "601"}
    rows = rule_rows.rule_rows("address_rules.csv", later, conflict)
    with pytest.raises(ValueError, match="another rule writes"):
        addresses.apply_address_rules(filings, addresses.build_address_fixes(rows))


def test_insert_preserves_source_values_and_sends_sql_nulls(monkeypatch):
    sent = []
    monkeypatch.setattr(tables, "execute_values", lambda cursor, sql, rows, page_size: sent.extend(rows))
    frame = pd.DataFrame({"first_name": ["JANE", pd.NA], "last_name": ["SMITH", "JONES"]})
    tables.insert_rows(None, "donors", frame)
    assert sent == [("Jane", "Smith"), (None, "Jones")]
    assert frame.at[0, "first_name"] == "JANE"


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


def test_the_load_stops_when_the_totals_differ():
    df = pd.DataFrame(
        {
            "committee_id": pd.array([1, 1, 2], dtype="Int64"),
            "two_year_transaction_period": [2024, 2024, 2026],
            "contribution_receipt_amount": [10.5, 4.5, 100.0],
        }
    )
    cursor = Mock(spec_set=["execute", "fetchall"])
    totals = [(1, 2024, 2, Decimal("15.00")), (2, 2026, 1, Decimal("100.00"))]
    cursor.fetchall.return_value = totals
    loader.check_loaded_totals(cursor, df)
    cursor.fetchall.return_value = totals[:1]
    with pytest.raises(RuntimeError, match="differ from the cleaned file"):
        loader.check_loaded_totals(cursor, df)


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


# Return one FEC API result for this sub_id.
def _filing(sub_id, **fields):
    return {
        "sub_id": sub_id,
        "transaction_id": f"T{sub_id}",
        "committee_id": "C00000001",
        "two_year_transaction_period": 2026,
        "contribution_receipt_date": "2026-08-31T00:00:00",
        "contribution_receipt_amount": 10,
        **fields,
    }


def test_pull_replaces_an_amended_filing_and_moves_the_rule_anchors(tmp_path, monkeypatch, caplog):
    with (tmp_path / "contributions.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=pull.RAW_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(pull.build_raw_row(sub_id, _filing(sub_id)) for sub_id in "123")
    (tmp_path / "rules").mkdir()
    (tmp_path / "rules" / "filing_corrections.csv").write_text("sub_id,note\n2,kept as reviewed\n", encoding="utf-8")
    (tmp_path / "donor_keys.csv").write_text("sub_id,donor_key\n2,abc\n", encoding="utf-8")
    page = {"results": [_filing("1"), _filing("9", transaction_id="T2", contributor_name="FIXED, NAME")]}
    page["pagination"] = {"count": 2}
    monkeypatch.setattr(paths, "RAW_FILINGS", tmp_path / "contributions.csv")
    monkeypatch.setattr(paths, "REPLACED_FILINGS", tmp_path / "replaced_filings.csv")
    monkeypatch.setattr(paths, "RULE_FILE_PATHS", (tmp_path / "rules" / "filing_corrections.csv",))
    monkeypatch.setattr(paths, "DONOR_KEYS_CACHE", tmp_path / "donor_keys.csv")
    session = Mock(spec_set=["headers", "get"], headers={})
    session.get.return_value = Mock(spec=pull.requests.Response, status_code=200, text="")
    session.get.return_value.json.return_value = page
    monkeypatch.setattr(pull.requests, "Session", lambda: session)
    monkeypatch.setenv("FEC_API_KEY", "test")
    monkeypatch.setenv("FEC_RPM", "600000")

    pull.pull_committee("C00000001", 2026, full=True)

    session.get.assert_called_once_with(pull.BASE_URL, params=ANY, timeout=pull.REQUEST_TIMEOUT)
    saved = common.read_rows(paths.RAW_FILINGS)
    assert [(row["sub_id"], row["contributor_name"]) for row in saved] == [("1", ""), ("9", "FIXED, NAME")]
    replaced = common.read_rows(paths.REPLACED_FILINGS)
    assert [(row["old_sub_id"], row["new_sub_id"]) for row in replaced] == [("2", "9"), ("3", "")]
    corrections = (tmp_path / "rules" / "filing_corrections.csv").read_text(encoding="utf-8")
    assert corrections == "sub_id,note\n9,kept as reviewed\n"
    assert (tmp_path / "donor_keys.csv").read_text(encoding="utf-8") == "sub_id,donor_key\n9,abc\n"
    assert "filing_corrections.csv: the FEC changed the text of filing 9" in caplog.text


@pytest.mark.parametrize("cut", ["2,T2,2026,C0000", "2,T2,2026,C0000\n"])
def test_pull_stops_on_a_row_an_interrupted_run_left_unfinished(tmp_path, monkeypatch, cut):
    monkeypatch.setattr(paths, "RAW_FILINGS", tmp_path / "contributions.csv")
    common.write_rows_atomic(paths.RAW_FILINGS, pull.RAW_COLUMNS, [_filing("1")])
    assert set(pull.read_saved_dates("C00000001", 2026)) == {"1"}
    with open(paths.RAW_FILINGS, "a", encoding="utf-8", newline="") as handle:
        handle.write(cut)
    with pytest.raises(pull.PullError, match="interrupted"):
        pull.read_saved_dates("C00000001", 2026)


# Return one filing of this day of August.
def _filed_on(sub_id, day):
    return _filing(sub_id, contribution_receipt_date=f"2026-08-{day}T00:00:00")


@pytest.mark.parametrize(("listed", "warned"), [(4, False), (5, True)])
def test_a_quick_pull_stops_past_the_last_saved_date_and_compares_the_counts(
    tmp_path, monkeypatch, caplog, listed, warned
):
    monkeypatch.setattr(paths, "RAW_FILINGS", tmp_path / "contributions.csv")
    monkeypatch.setenv("FEC_API_KEY", "test")
    saved = [pull.build_raw_row(sub_id, _filed_on(sub_id, day)) for sub_id, day in (("1", 10), ("2", 20))]
    common.write_rows_atomic(paths.RAW_FILINGS, pull.RAW_COLUMNS, saved)
    days = [[("4", 30), ("3", 20)], [("2", 20), ("1", 10)], [("never read", "01")]]
    pages = [{"results": [_filed_on(*each) for each in page], "pagination": {"count": listed}} for page in days]
    monkeypatch.setattr(pull, "iter_pages", lambda query: iter(pages))

    pull.pull_committee("C00000001", 2026, full=False)

    assert [row["sub_id"] for row in common.read_rows(paths.RAW_FILINGS)] == ["1", "2", "4", "3"]
    assert ("--full" in caplog.text) == warned


def test_a_filing_with_no_name_stops_at_a_gate():
    nameless = _row("2", "DOE, JO", "CITY", "NY", "10001", "1 ELM ST") | {"contributor_last_name": None}
    df = pd.DataFrame([_row("1", "DOE, JO", "CITY", "NY", "10001", "1 ELM ST"), nameless])
    df["previous_employer"], df["donor_key"] = None, ["a", "b"]
    assert gates.run_quality_gates(df) == ["every filing has a last name: 1 filing(s) do not, the first 2"]


def test_a_pull_cut_before_the_raw_file_is_rewritten_keeps_the_record_of_replaced_filings(tmp_path, monkeypatch):
    for name in ("RAW_FILINGS", "REPLACED_FILINGS", "DONOR_KEYS_CACHE"):
        monkeypatch.setattr(paths, name, tmp_path / f"{name}.csv")
    monkeypatch.setattr(paths, "RULE_FILE_PATHS", ())
    rows = [pull.build_raw_row(sub_id, _filing(sub_id, transaction_id="T1")) for sub_id in "19"]
    common.write_rows_atomic(paths.RAW_FILINGS, pull.RAW_COLUMNS, rows)
    with monkeypatch.context() as cut, pytest.raises(OSError, match="cut"):
        cut.setattr(common, "write_rows_atomic", Mock(side_effect=OSError("cut")))
        pull.drop_replaced("C00000001", 2026, {"9"})
    pull.drop_replaced("C00000001", 2026, {"9"})
    assert [row["old_sub_id"] for row in common.read_rows(paths.REPLACED_FILINGS)] == ["1"]
    assert [row["sub_id"] for row in common.read_rows(paths.RAW_FILINGS)] == ["9"]


def test_a_filing_the_fec_re_issued_is_not_a_new_place():
    filed = ("keyA", "HABER, JOEL", "CITY", "02116", "1 ELM ST")
    moved = ("keyA", "HABER, JOEL", "CITY", "02999", "9 OAK ST")
    rules = rule_rows.identity_rules()
    same = changes.build_report(_cleaned(("1", *filed)), _cleaned(("2", *filed)), rules)
    assert changes.NEW_PLACE not in set(same["kind"])
    other = changes.build_report(_cleaned(("1", *filed)), _cleaned(("2", *moved)), rules)
    assert changes.NEW_PLACE in set(other["kind"])


@pytest.mark.parametrize("firsts", [["SAM J", "SAM K"], ["SAM K", "SAM J"]])
def test_equally_frequent_name_spellings_show_the_first_in_alphabetical_order(firsts):
    assert donor_names.choose_donor_name(["SMITH", "SMITH"], firsts) == ("SMITH", "SAM J", "")


def test_residential_building_is_a_house_but_a_residential_area_is_not():
    address = {"house_number": "12", "state_code": "US-NY", "postcode": "10001"}
    result = {"type": "residential", "address": address, "lat": "40.7", "lon": "-74.0"}
    key = "12 MAIN ST|NEW YORK|NY|10001"
    assert services._read_nominatim_answer([result], key) is None
    building = {**result, "category": "building"}
    point = services._read_nominatim_answer([building], key)
    assert (point["lat"], point["lng"]) == (40.7, -74.0)
    assert services._read_nominatim_answer([building], "13 MAIN ST|NEW YORK|NY|10001") is None


# FRANCIS and FRANCES at one street are two donors.
def test_a_man_and_a_woman_one_letter_apart_at_one_house_stay_two_people():
    rows = [
        _row("1", "SMITH, FRANCIS", "BOSTON", "MA", "02110", "1 MAIN ST"),
        _row("2", "SMITH, FRANCES", "BOSTON", "MA", "02110", "1 MAIN ST"),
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


# A row written V.P. is never matched: refused.
def test_an_occupation_row_no_tidied_box_reaches_stops_the_run():
    row = {"text": "V.P.", "occupation": "VICE PRESIDENT", "status": "", "category": "", "source": "test"}
    rows = rule_rows.rule_rows("occupations.csv", row)
    with pytest.raises(ValueError, match="no filed box keeps"):
        work.build_occupations(rows)


# A Canadian postal code gives no US ZIP.
def test_a_zip_with_letters_is_no_zip_and_no_proof():
    assert addresses.get_five_digit_zip("M5V 3L9") == ""


def test_two_rules_of_one_donor_that_differ_stop_the_run_and_never_overwrite():
    donor_of = {"1": "a", "2": "a", "3": "b"}
    same = common.map_rules_to_donors([("1", "ACME"), ("2", "ACME"), ("3", "ZINC")], donor_of, "test")
    assert same == {"a": "ACME", "b": "ZINC"}
    with pytest.raises(ValueError, match="'ACME', and 'ZINC' at filing 2"):
        common.map_rules_to_donors([("1", "ACME"), ("2", "ZINC")], donor_of, "test")


def test_a_retired_filing_takes_the_reviewed_company_then_its_own_then_the_last_earlier():
    company_names = companies.build_company_names([])
    rules = work.WorkRules(company_names, work.build_occupations(rule_rows.rule_rows("occupations.csv")))
    df = pd.DataFrame(
        {
            "sub_id": list("123456"),
            "donor_key": ["a", "a", "a", "b", "b", "h"],
            "entity_type": "INDIVIDUAL",
            "identity_status": ["confirmed"] * 5 + ["held"],
            "contribution_receipt_date": pd.to_datetime([f"2026-0{month}-01" for month in (1, 2, 3, 1, 2, 1)]),
        }
    )
    company = pd.Series(["ACME", "", "ZINC", "OLD", "OWN", "HELD CO"])
    status = pd.Series([None, "retired", "retired", None, "retired", "retired"])
    reviewed = ({"sub_id": "4", "previous_employer": "REVIEWED"}, {"sub_id": "6", "previous_employer": "REVIEWED"})
    found = work.find_previous_employers(df, company, status, reviewed, rules)
    assert found.tolist() == ["", "ACME", "ZINC", "", "REVIEWED", "HELD CO"]


def test_a_write_that_fails_leaves_the_file_as_it_was_and_no_temporary_file(tmp_path):
    path = tmp_path / "file.json"
    common.write_json_atomic(path, {"a": 1})
    with pytest.raises(TypeError):
        common.write_json_atomic(path, {"a": object()})
    assert path.read_text(encoding="utf-8") == '{"a": 1}'
    assert [each.name for each in tmp_path.iterdir()] == ["file.json"]
