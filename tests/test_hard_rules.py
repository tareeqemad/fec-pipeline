"""The owner's hard rules the golden sample may not hold."""

import csv
from decimal import Decimal

import pandas as pd
import pytest

from fec import changes, paths, pull
from fec.database import load
from fec.match import phases, proof
from tests import rule_rows


def _row(sub_id, name, city, state, zip5, street, employer="ACME LLP"):
    """Return one filing of a person, named LAST, FIRST."""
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
        "contribution_receipt_date": "2024-03-05",
        "contribution_receipt_amount": 100.0,
        "_generational_suffix": "",
    }


def _keys(rows, *identity_rows):
    """Return each filing's donor key and identity status."""
    df = phases.identify_donors(pd.DataFrame(rows), rule_rows.identity_rules(*identity_rows), {})[0]
    return dict(zip(df["sub_id"], df["donor_key"], strict=True)), dict(
        zip(df["sub_id"], df["identity_status"], strict=True)
    )


def _proposal_kinds(rows, *identity_rows):
    """Return the kinds of the identity proposals of these rows."""
    identity = rule_rows.identity_rules(*identity_rows)
    df, unproven = phases.identify_donors(pd.DataFrame(rows), identity, {})
    df["identity_status"] = "confirmed"
    return proof.list_identity_proposals(df, unproven, {}, identity.proposed_merges)["kind"].tolist()


def _two_cities(street_b="2 OAK ST", zip_b="91436", employer=None):
    """Return one name filed in two cities of one state."""
    return [
        _row("601", "QUILLBERG, ROCHELLE", "ENCINO", "CA", "91316", "1 ELM ST", employer),
        _row("602", "QUILLBERG, ROCHELLE", "WOODLAND HILLS", "CA", zip_b, street_b, employer),
    ]


def test_one_name_in_one_state_without_proof_stays_two_donors_and_is_listed():
    donor_keys, _ = _keys(_two_cities())
    assert donor_keys["601"] != donor_keys["602"]
    assert _proposal_kinds(_two_cities()) == ["no_shared_proof"]


@pytest.mark.parametrize("shared", [{"street_b": "1 ELM ST"}, {"employer": "ACME LLP"}])
def test_continuity_across_different_zip_codes(shared):
    donor_keys, _ = _keys(_two_cities(**shared))
    assert donor_keys["601"] == donor_keys["602"]


def test_zip_alone_cannot_join_same_name_at_different_homes():
    donor_keys, _ = _keys(_two_cities(zip_b="91316"))
    assert donor_keys["601"] != donor_keys["602"]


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


def test_a_held_filing_counts_toward_nobody():
    rows = [_row(sub_id, "GOLDSTEIN, RICHARD", "BOCA RATON", "FL", "33432", "9 OTHER ST") for sub_id in "123"]
    donor_keys, status = _keys(rows, {"action": "hold", "sub_id": "3", "group": "GOLDSTEIN, RICHARD | unproven"})
    assert donor_keys["1"] == donor_keys["2"] != donor_keys["3"]
    assert status == {"1": "confirmed", "2": "confirmed", "3": "held"}


def _cleaned(*filings):
    """Return cleaned filings (sub_id, key, name, city, zip, street)."""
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
    return pd.DataFrame(rows).set_index("sub_id")


def test_a_join_or_split_of_earlier_donors_stops_until_a_reviewed_row_says_why():
    haber_a = ("1", "keyA", "HABER, ROBERT", "BROOKLINE", "02445", "120 SEAVER ST")
    haber_b = ("2", "keyB", "HABER, ROBERT", "WELLESLEY", "02482", "36 RIDGE HILL FARM RD")
    friedman_a = ("3", "keyC", "FRIEDMAN, HOWARD", "BALTIMORE", "21209", "6201 GREEN MEADOW WAY")
    friedman_b = ("4", "keyC", "FRIEDMAN, HOWARD", "PIKESVILLE", "21282", "PO BOX 32196")
    before = _cleaned(haber_a, haber_b, friedman_a, friedman_b)
    after = _cleaned(haber_a, ("2", "keyA", *haber_b[2:]), friedman_a, ("4", "keyF", *friedman_b[2:]))
    report = changes.build_report(before, after, rule_rows.identity_rules(), rule_rows.identity_rules())
    assert sorted(report.loc[report["reviewed"].ne("yes"), "kind"]) == ["joined", "split"]
    with pytest.raises(SystemExit):
        changes.stop_on_unreviewed(report)
    merge = {"action": "merge_keys", "sub_id_a": "1", "sub_id_b": "2"}
    apart = {"action": "separate", "name_a": "FRIEDMAN, HOWARD", "name_b": "FRIEDMAN, HOWARD"}
    apart |= {"city_a": "BALTIMORE", "state_a": "MA", "city_b": "PIKESVILLE", "state_b": "MA"}
    reviewed = rule_rows.identity_rules(merge, apart)
    changes.stop_on_unreviewed(changes.build_report(before, after, reviewed, reviewed))


class TotalsCursor:
    """A cursor that returns fixed totals."""

    def __init__(self, rows):
        """Keep the rows to return."""
        self.rows = rows

    def execute(self, _sql):
        """Run nothing."""

    def fetchall(self):
        """Return the fixed totals."""
        return self.rows


def test_the_load_stops_when_the_totals_differ_or_a_donor_has_two_names():
    df = pd.DataFrame(
        {
            "committee_id": pd.array([1, 1, 2], dtype="Int64"),
            "two_year_transaction_period": [2024, 2024, 2026],
            "contribution_receipt_amount": [10.5, 4.5, 100.0],
            "donor_key": ["a", "b", "b"],
            "contributor_first_name": ["JO", "JAN", "JANE"],
            "contributor_last_name": ["DOE", "DOE", "DOE"],
        }
    )
    load.check_loaded_totals(TotalsCursor([(1, 2024, 2, Decimal("15.00")), (2, 2026, 1, Decimal("100.00"))]), df)
    with pytest.raises(RuntimeError, match="differ from the cleaned file"):
        load.check_loaded_totals(TotalsCursor([(1, 2024, 2, Decimal("15.00"))]), df)
    load.check_one_name_per_donor(df, {"b"})
    with pytest.raises(ValueError, match="1 donors are shown under two names, the first b"):
        load.check_one_name_per_donor(df, set())


class Answer:
    """An FEC API answer of one page."""

    def __init__(self, page):
        """Keep the page; the status is 200."""
        self.page = page
        self.status_code = 200
        self.text = ""

    def raise_for_status(self):
        """Raise nothing."""

    def json(self):
        """Return the page."""
        return self.page


class Session:
    """A session that answers every request with one page."""

    def __init__(self, page):
        """Keep the page."""
        self.page = page
        self.headers = {}

    def get(self, _url, params, timeout):
        """Return the page."""
        return Answer(self.page)


def _filing(sub_id, **fields):
    """Return one FEC API result for this sub_id."""
    return {
        "sub_id": sub_id,
        "transaction_id": f"T{sub_id}",
        "committee_id": "C00000001",
        "two_year_transaction_period": 2026,
        "contribution_receipt_date": "2026-08-31T00:00:00",
        "contribution_receipt_amount": 10,
        **fields,
    }


def _read(path):
    """Return the rows of a CSV file."""
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_pull_replaces_an_amended_filing_and_moves_the_rule_anchors(tmp_path, monkeypatch):
    with (tmp_path / "contributions.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=pull.COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(pull.build_raw_row(sub_id, _filing(sub_id)) for sub_id in "123")
    (tmp_path / "rules").mkdir()
    (tmp_path / "rules" / "filing_corrections.csv").write_text("sub_id,note\n2,kept as reviewed\n", encoding="utf-8")
    (tmp_path / "donor_keys.csv").write_text("sub_id,donor_key\n2,abc\n", encoding="utf-8")
    page = {"results": [_filing("1"), _filing("9", transaction_id="T2", contributor_name="FIXED, NAME")]}
    page["pagination"] = {"count": 2}
    monkeypatch.setattr(paths, "RAW_FILINGS", tmp_path / "contributions.csv")
    monkeypatch.setattr(paths, "REPLACED_FILINGS", tmp_path / "replaced_filings.csv")
    monkeypatch.setattr(paths, "RULES_DIR", tmp_path / "rules")
    monkeypatch.setattr(paths, "DONOR_KEYS_CACHE", tmp_path / "donor_keys.csv")
    monkeypatch.setattr(pull.requests, "Session", lambda: Session(page))
    monkeypatch.setenv("FEC_API_KEY", "test")
    monkeypatch.setenv("FEC_RPM", "600000")

    pull.pull_committee("C00000001", 2026)

    saved = _read(tmp_path / "contributions.csv")
    assert [(row["sub_id"], row["contributor_name"]) for row in saved] == [("1", ""), ("9", "FIXED, NAME")]
    replaced = _read(tmp_path / "replaced_filings.csv")
    assert [(row["old_sub_id"], row["new_sub_id"]) for row in replaced] == [("2", "9"), ("3", "")]
    corrections = (tmp_path / "rules" / "filing_corrections.csv").read_text(encoding="utf-8")
    assert corrections == "sub_id,note\n9,kept as reviewed\n"
    assert (tmp_path / "donor_keys.csv").read_text(encoding="utf-8") == "sub_id,donor_key\n9,abc\n"


def test_reversed_proposals_count_money_once_and_keep_both_sources():
    df, unproven = phases.identify_donors(pd.DataFrame(_two_cities()), rule_rows.identity_rules(), {})
    proposals = (
        {"sub_id_a": "601", "sub_id_b": "602", "evidence": "first", "source": "A"},
        {"sub_id_a": "602", "sub_id_b": "601", "evidence": "second", "source": "B"},
    )
    report = proof.list_identity_proposals(df, unproven, {}, proposals)
    assert report["money"].tolist() == [200.0]
    assert report["evidence"].tolist() == ["first | second"]
    assert report["source"].tolist() == ["A | B"]


@pytest.mark.parametrize(
    ("first", "second", "suffix"),
    [("ALEX", "ALEXA", ""), ("SAM", "SAM", "JR"), ("ROBERT", "BOB", ""), ("JOHN PAUL", "JOHN SAUL", "")],
)
def test_shared_home_and_job_cannot_resolve_ambiguous_names(first, second, suffix):
    rows = [
        _row("81", f"SMITH, {first}", "BOSTON", "MA", "02110", "1 MAIN ST"),
        _row("82", f"SMITH, {second}", "BOSTON", "MA", "02110", "1 MAIN ST") | {"_generational_suffix": suffix},
    ]
    donor_keys, _ = _keys(rows)
    assert donor_keys["81"] != donor_keys["82"]


def test_reviewed_filing_separation_blocks_an_indirect_manual_join():
    rows = [
        _row(str(i), f"SMITH, {name}", "BOSTON", "MA", "02110", "1 MAIN ST")
        for i, name in enumerate(["ROBERT", "BOB", "ROB"])
    ]
    apart = {"action": "separate_filings", "sub_id_a": "0", "sub_id_b": "1", "evidence": "ambiguous"}
    merges = [{"action": "merge_keys", "sub_id_a": side, "sub_id_b": "2"} for side in ("0", "1")]
    with pytest.raises(ValueError, match="Separated filings"):
        _keys(rows, apart, *merges)


def test_reviewing_one_pair_does_not_approve_a_three_way_split():
    before = _cleaned(*[(i, "old", "SMITH, SAM", "BOSTON", "02110", "1 MAIN ST") for i in "123"])
    before["contributor_name"] = "SMITH, SAM"
    after = before.copy()
    after["donor_key"] = ["a", "b", "c"]
    apart = {"action": "separate_filings", "sub_id_a": "1", "sub_id_b": "2", "evidence": "different names"}
    reviewed = rule_rows.identity_rules(apart)
    split = pd.Series({"old": ["a", "b", "c"]})
    assert changes.list_splits(before, after, split, reviewed)[0]["reviewed"] == changes.NOT_REVIEWED
    assert (
        changes.list_splits(before, after, pd.Series({"old": ["a", "b"]}), reviewed)[0]["reviewed"] == changes.REVIEWED
    )


def test_recipient_suffix_evidence_is_limited_to_one_filing():
    rows = [_row(i, "LEE, SAM", "BOSTON", "MA", "02110", "1 MAIN ST") for i in "123"]
    rows[0]["_generational_suffix"] = "JR"
    rule = {"action": "confirm_suffix", "group": "JR", "name_a": "LEE, SAM", "sub_id": "2", "evidence": "recipient"}
    assigned, _ = _keys(rows, rule)
    assert assigned["1"] == assigned["2"] != assigned["3"]
    with pytest.raises(ValueError, match="confirmed suffix"):
        _keys(rows, rule | {"sub_id": "1", "group": "SR"})
    with pytest.raises(ValueError, match="confirmed suffix"):
        _keys(rows, rule | {"name_a": "LEE, SAMUEL"})


def test_reviewed_anchors_cannot_authorize_another_resulting_key():
    rows = [(str(i), key, "CASE, ALEX", "BOSTON", "02110", "1 MAIN ST") for i, key in enumerate(["a", "b", "a", "b"])]
    before = _cleaned(*rows)
    after = before.copy()
    after["donor_key"] = ["approved", "approved", "unrelated", "unrelated"]
    link = {"action": "merge_keys", "sub_id_a": "0", "sub_id_b": "1"}
    policy = rule_rows.identity_rules(link)
    report = changes.build_report(before, after, policy, policy)
    joined = report[report.kind.eq(changes.JOINED)]
    assert dict(zip(joined.donor_key, joined.reviewed, strict=True)) == {"approved": "yes", "unrelated": "no"}


def test_unrelated_merge_cannot_authorize_a_new_place():
    a = ("1", "a", "CASE, ALEX", "BOSTON", "02110", "1 MAIN ST")
    b = ("2", "a", *a[2:])
    c = ("3", "a", "CASE, ALEX", "WELLESLEY", "02482", "36 RIDGE HILL FARM RD")
    before = _cleaned(a, b)
    after = changes.add_status_and_name(_cleaned(a, b, c), set())
    assert changes.list_new_places(before, after, {"a"}, (("1", "2"),))[0]["reviewed"] == "no"
    assert changes.list_new_places(before, after, {"a"}, (("1", "3"),))[0]["reviewed"] == "yes"


@pytest.mark.parametrize("separator", ["/", " & ", " AND ", " + "])
def test_joint_receipts_cannot_merge_with_family_or_each_other(separator):
    names = ["DOE, SAM", "DOE, PAT", f"DOE, SAM{separator}PAT", f"DOE, SAM{separator}PAT"]
    rows = [_row(str(i), name, "NEW YORK", "NY", "10001", "1 MAIN ST") for i, name in enumerate(names)]
    rows[3]["contribution_receipt_amount"] = -100.0
    links = rule_rows.identity_rules({"action": "merge_keys", "sub_id_a": "0", "sub_id_b": "2"})
    result, _ = phases.identify_donors(pd.DataFrame(rows), links, {})
    assert result["identity_status"].tolist() == ["confirmed", "confirmed", "held", "held"]
    assert result["donor_key"].nunique() == 4
    assert result["contribution_receipt_amount"].tolist() == [100, 100, 100, -100]
    assert result["_joint_unallocated"].tolist() == [False, False, True, True]
    assert _keys(rows)[0] == _keys(rows[::-1])[0]


def test_joint_rules_cover_fused_names_without_guessing_middle_names():
    rows = [
        _row(str(i), name, "NEW YORK", "NY", "10001", "1 MAIN ST")
        for i, name in enumerate(["DOE, SAMPAT", "DOE, SAMPAT", "DOE, SAM ANDREW", "DOE, SAM ANDREW"])
    ]
    address = {
        "action": "joint_hold_address",
        "name_a": "DOE, SAMPAT",
        "street_a": "1 MAIN ST",
        "zip_a": "10001",
        "group": "A",
        "evidence": "two names",
    }
    filing = {"action": "joint_hold", "sub_id": "2", "group": "B", "evidence": "two names"}
    ids, status = _keys(rows, address, filing)
    assert len(set(ids.values())) == 4
    assert status == {"0": "held", "1": "held", "2": "held", "3": "confirmed"}


def test_changed_joint_keys_are_reported_without_attribution():
    before = pd.DataFrame(
        {
            "donor_key": ["old", "old"],
            "identity_status": ["held", "held"],
            "contribution_receipt_amount": [25, -5],
            "contributor_name": ["JOINT", "JOINT"],
        },
        index=["1", "2"],
    )
    after = before.assign(donor_key=["one", "two"])
    changes_found = changes.list_held_key_changes(before, after)
    assert [row["money"] for row in changes_found] == [25, -5]
    assert [row["name"] for row in changes_found] == ["", ""]
