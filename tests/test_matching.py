"""Tests of donor matching: keys, phases, holds and names."""

import pandas as pd
import pytest

from fec.match import donor_names, keys, phases, proof
from tests import rule_rows


def _row(sub_id, name, first, last, city, state, zip5, street, employer="ACME LLP", occupation="ATTORNEY"):
    """Return one filing row for matching."""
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
        "contributor_occupation": occupation,
        "occupation_category": "LEGAL",
        "committee_type": None,
        "contribution_receipt_date": "2024-03-05",
        "contribution_receipt_amount": 100.0,
        "_generational_suffix": "",
    }


OLD_ROWS = [
    _row("101", "SHTREMBERG, VICTOR", "VICTOR", "SHTREMBERG", "ENCINO", "CA", "91316", "123 MAPLE ST"),
    _row("102", "SHTREMBERG, VICTOR", "VICTOR", "SHTREMBERG", "LOS ANGELES", "CA", "91316", "123 MAPLE ST"),
    _row("103", "NULL, KAREN", "KAREN", "NULL", "WESTPORT", "CT", "06880", "9 ELM RD", employer="YALE"),
]


NEW_ROWS = [
    _row("201", "SHTREMBERG, VICTOR", "VICTOR", "SHTREMBERG", "LOS ANGELES", "CA", "91316", "123 MAPLE ST"),
    _row("202", "NULL, KAREN", "KAREN", "NULL", "WESTPORT", "CT", "06880", "9 ELM RD", employer="YALE"),
]


def _identify(rows, reviewed_rules=None):
    """Run identify_donors on these rows."""
    return phases.identify_donors(pd.DataFrame(rows), reviewed_rules or keys.IdentityRules(), {})[0]


def _proposals(rows, reviewed_rules=None, cache=None):
    """Return the identity proposals of these rows, all confirmed."""
    reviewed_rules = reviewed_rules or keys.IdentityRules()
    df, unproven = phases.identify_donors(pd.DataFrame(rows), reviewed_rules, {})
    df["identity_status"] = "confirmed"
    return proof.list_identity_proposals(df, unproven, cache or {}, reviewed_rules.proposed_merges)


def _keys(df):
    """Return each filing's donor key."""
    return dict(zip(df["sub_id"], df["donor_key"]))


def test_same_donor_gets_one_key():
    donor_keys = _keys(_identify(OLD_ROWS + NEW_ROWS))
    assert donor_keys["101"] == donor_keys["102"] == donor_keys["201"]


def test_same_name_retirees_need_real_shared_evidence():
    retired = {"employer": None, "occupation": "RETIRED"}
    rows = [
        _row("501", "PORTER, DAVID", "DAVID", "PORTER", "PRAIRIE VILLAGE", "KS", "66208", "PO BOX 8770", **retired),
        _row(
            "502", "PORTER, DAVID", "DAVID", "PORTER", "MARYLAND HEIGHTS", "MO", "63043", "12459 GLENBUSH DR", **retired
        ),
    ]
    for row in rows:
        row["occupation_category"] = "RETIRED"
    donor_keys = _keys(_identify(rows))
    assert donor_keys["501"] != donor_keys["502"]


def test_keys_stay_with_their_filings_across_runs():

    df = pd.DataFrame(
        {
            "sub_id": ["1", "2", "3", "4", "5", "6"],
            "entity_type": ["INDIVIDUAL"] * 6,
            "donor_key": ["new-a", "new-a", "new-a", "new-b", "new-b", "new-c"],
        }
    )
    earlier = {"1": "old-a", "2": "old-a", "3": "old-x", "4": "old-b", "5": "old-a"}
    lost = keys.keep_earlier_keys(df, earlier, skip=pd.Series(False, index=df.index))
    assert df["donor_key"].tolist() == ["old-a", "old-a", "old-a", "old-b", "old-b", "new-c"]
    assert lost == ["old-x"]


def test_a_nickname_row_matches_a_short_first_name_on_proof():
    rows = [
        _row("601", "WULIGER, TIMOTHY", "TIMOTHY", "WULIGER", "SOLON", "OH", "44139", "7 OAK LN"),
        _row("602", "WULIGER, TIM", "TIM", "WULIGER", "SOLON", "OH", "44139", "7 OAK LN"),
        _row("603", "WULIGER, TIM", "TIM", "WULIGER", "AUSTIN", "TX", "78701", "90 ELM ST", employer="DELL"),
    ]
    donor_keys = _keys(_identify(rows))
    assert donor_keys["601"] == donor_keys["602"] != donor_keys["603"]


def test_a_short_form_with_no_nickname_row_matches_neither_long_name():
    rows = [
        _row("611", "HALE, MARIANNE", "MARIANNE", "HALE", "SOLON", "OH", "44139", "7 OAK LN"),
        _row("612", "HALE, MARISOL", "MARISOL", "HALE", "SOLON", "OH", "44139", "7 OAK LN"),
        _row("613", "HALE, MARI", "MARI", "HALE", "SOLON", "OH", "44139", "7 OAK LN"),
    ]
    donor_keys = _keys(_identify(rows))
    assert len({donor_keys["611"], donor_keys["612"], donor_keys["613"]}) == 3


def test_same_words_in_another_order_are_one_name():
    place = ("BAL HARBOUR", "FL", "33154", "10201 COLLINS AVE")
    rows = [
        _row("621", "GAHFI, ALBERT", "ALBERT", "GAHFI", *place),
        _row("622", "GAHFI, MENACHEM ALBERT", "MENACHEM ALBERT", "GAHFI", *place),
        _row("623", "GAHFI, ALBERT MENACHEM", "ALBERT MENACHEM", "GAHFI", *place),
        _row("624", "FARAHI, DAVID-JACQUES", "DAVID-JACQUES", "FARAHI", "DENVER", "CO", "80206", "373 GARFIELD ST"),
        _row("625", "FARAHI, DAVID JACQUES", "DAVID JACQUES", "FARAHI", "DENVER", "CO", "80206", "373 GARFIELD ST"),
    ]
    donor_keys = _keys(_identify(rows))
    assert donor_keys["621"] == donor_keys["622"] == donor_keys["623"]
    assert donor_keys["624"] == donor_keys["625"]


def test_held_filing_takes_no_part_in_matching():
    held = rule_rows.identity_rules({"action": "hold", "sub_id": "633", "group": "GOLDSTEIN, RICHARD | unproven"})
    rows = [
        _row("631", "GOLDSTEIN, RICHARD", "RICHARD", "GOLDSTEIN", "BOCA RATON", "FL", "33432", "9 OTHER ST"),
        _row("632", "GOLDSTEIN, RICHARD", "RICHARD", "GOLDSTEIN", "BOCA RATON", "FL", "33432", "9 OTHER ST"),
        _row("633", "GOLDSTEIN, RICHARD", "RICHARD", "GOLDSTEIN", "BOCA RATON", "FL", "33432", "9 OTHER ST"),
    ]
    df = _identify(rows, held)
    keys_ = _keys(df)
    assert keys_["631"] == keys_["632"] != keys_["633"]
    assert df.set_index("sub_id")["identity_status"].to_dict() == {
        "631": "confirmed",
        "632": "confirmed",
        "633": "held",
    }


def _names(filed):
    """Return the surname and given names choose_donor_name shows."""

    firsts, lasts = [first for first, _ in filed], [last for _, last in filed]
    surname, given, _ = donor_names.choose_donor_name(lasts, firsts)
    return surname, sorted({given_name or "" for given_name in given})


def test_a_donor_gets_one_surname_and_the_first_name_filed_most():
    assert _names([("HAL", "TARR")] * 5 + [("HALLEY", "TARR")]) == ("TARR", ["HAL"])
    assert _names([("ZIPORA", "ARISON")] * 5 + [("ZIPORAH", "ARISON")]) == ("ARISON", ["ZIPORA"])
    assert _names([("ELIE", "GORDIS")] * 2 + [("ELIHU", "GORDIS")]) == ("GORDIS", ["ELIE"])
    filed = [("ITZHAK", "EZRATTI")] * 8 + [("ITCHKO", "EZRATTI")] * 5 + [("ITITCHKO", "EZRATTI")]
    assert _names(filed) == ("EZRATTI", ["ITZHAK"])
    assert _names([("STEPHEN", "RITCHIE")] * 9 + [("STEVE", "RITCHIE")] * 2 + [("STEVEN", "RITCHIE")]) == (
        "RITCHIE",
        ["STEPHEN"],
    )


def test_a_short_form_counts_for_the_full_name_the_donor_files():
    assert _names([("MATT", "ENGEL")] * 3 + [("MATTHEW", "ENGEL")]) == ("ENGEL", ["MATTHEW"])
    assert _names([("BILL", "STONE")] * 9 + [("WILLIAM", "STONE")]) == ("STONE", ["WILLIAM"])
    assert _names([("BRAD", "GREEN")] * 4 + [("BRADLEY", "GREEN")]) == ("GREEN", ["BRADLEY"])
    assert _names([("JON", "LAVINE")] * 5 + [("JONATHAN", "LAVINE")] * 2 + [("JOHN", "LAVINE")]) == (
        "LAVINE",
        ["JONATHAN"],
    )
    assert _names([("MARTY", "GROSS")] * 3 + [("MARTIN", "GROSS")]) == ("GROSS", ["MARTY"])
    assert _names([("STEVE", "ROSENBERG")] * 5 + [("STEPHEN", "ROSENBERG")] * 3) == ("ROSENBERG", ["STEPHEN"])
    assert _names([("FRED", "TOBIS")] * 14 + [("FREDRIC", "TOBIS")] * 3) == ("TOBIS", ["FREDRIC"])


def test_a_given_name_with_no_first_word_stays_as_filed():
    assert _names([("(BOB)", "SMITH")]) == ("SMITH", ["(BOB)"])
    assert _names([("(BOB)", "SMITH"), ("ROBERT", "SMITH")])[0] == "SMITH"


def test_a_tie_shows_the_longer_name_then_the_first_in_alphabetical_order():
    assert _names([("JORDON", "GLAZER"), ("JORDAN", "GLAZER")]) == ("GLAZER", ["JORDAN"])
    assert _names([("CARLYN", "BELL"), ("CAROLYN", "BELL")]) == ("BELL", ["CAROLYN"])
    assert _names([("A J", "ROBINSON"), ("AJ", "ROBINSON")]) == ("ROBINSON", ["A J"])


def test_two_first_names_no_row_links_are_listed():

    assert donor_names.list_unlinked_first_names(["HAL"] * 3 + ["HALLEY"]) == "HAL 3; HALLEY 1"
    assert donor_names.list_unlinked_first_names(["BILL", "WILLIAM", "W"]) == ""
    assert donor_names.list_unlinked_first_names(["STEPHEN", "STEVEN"]) == ""
    assert donor_names.list_unlinked_first_names(["STEPHEN", "STEVE", "STEVEN"]) == ""
    assert donor_names.list_unlinked_first_names(["DAN", "DANNY"]) == ""
    assert donor_names.list_unlinked_first_names(["ED", "EDDIE"]) == ""


def test_the_middle_and_surname_rules_stay():
    assert _names([("ALIZA", "GUREN")] * 3 + [("ALIZA KARNEY", "GUREN"), ("ALIZA", "KARNEY GUREN")]) == (
        "GUREN",
        ["ALIZA KARNEY"],
    )
    assert _names([("JILL", "HARMATZ SANDERS")] * 3 + [("JILL", "SANDERS")]) == ("HARMATZ SANDERS", ["JILL"])
    assert _names([("RICHARD", "A FREEDMAN")]) == ("FREEDMAN", ["RICHARD A"])
    assert _names([("JOSH KRAFT", "KRAFT"), ("JOSH", "KRAFT")]) == ("KRAFT", ["JOSH"])
    assert _names([("EPHRAIM", "WERNICK")] * 3 + [("EPHRAIM (FRY)", "WERNICK"), ("EPHRAIM FRY", "WERNICK")]) == (
        "WERNICK",
        ["EPHRAIM"],
    )
    assert _names([("HANNA-ESTHER", "BEGOUN"), ("HANNA ESTHER", "BEGOUN")]) == ("BEGOUN", ["HANNA-ESTHER"])
    assert _names([("P R", "ZITELMAN")] * 2 + [("P RICHARD", "ZITELMAN")]) == ("ZITELMAN", ["P RICHARD"])
    assert _names([("PAMELA", "WAGONER")] * 4 + [("PAMELA KAUFMAN", "WAGONER")] * 3) == ("WAGONER", ["PAMELA KAUFMAN"])
    assert _names([("CARLOS", "MICHAN")] * 19 + [("CARLOS DAVID", "MICHAN")] * 2) == (
        "MICHAN",
        ["CARLOS", "CARLOS DAVID"],
    )
    filed = [("EILEEN", "WESLEY")] * 2 + [("EILEEN GLASSEE", "WESLEY")] * 3 + [("EILEEN GLASSER", "WESLEY")] * 3
    assert _names(filed) == ("WESLEY", ["EILEEN", "EILEEN GLASSEE", "EILEEN GLASSER"])
    assert _names([("JOHN M", "STONE")] * 4 + [("JOHN PAUL", "STONE")] * 3) == ("STONE", ["JOHN M", "JOHN PAUL"])
    filed = [("MARGERY", "GOTTESMAN")] * 2 + [("MARGERY ARCHIE", "GOTTESMAN")] * 3 + [("ARCHIE", "GOTTESMAN")]
    assert _names(filed) == ("GOTTESMAN", ["ARCHIE", "MARGERY", "MARGERY ARCHIE"])


def test_a_strangers_filings_change_no_donors_name():

    def shown(rows):
        """Return the names shown for these filings."""
        df = pd.DataFrame(
            {
                "sub_id": [str(position) for position in range(len(rows))],
                "entity_type": ["INDIVIDUAL"] * len(rows),
                "donor_key": [key for key, _ in rows],
                "contributor_first_name": [first for _, first in rows],
                "contributor_last_name": ["TARR"] * len(rows),
                "contributor_name": [f"TARR, {first}" for _, first in rows],
            }
        )
        donor_names.name_donors(df, df["donor_key"], {})
        return df

    alone = shown([("a", "HAL")] * 2 + [("a", "HALLEY")])
    among = shown([("a", "HAL")] * 2 + [("a", "HALLEY")] + [("b", "HALLEY")] * 50)
    assert alone["contributor_name"].tolist() == among["contributor_name"].tolist()[:3] == ["TARR, HAL"] * 3
    assert among["contributor_name_filed"].tolist()[:3] == ["TARR, HAL", "TARR, HAL", "TARR, HALLEY"]
    assert alone["_first_name_forms"].tolist() == ["HAL 2; HALLEY 1"] * 3


def test_a_reviewed_merge_joins_the_donors_of_its_two_filings_only():
    reviewed = rule_rows.identity_rules({"action": "merge_keys", "sub_id_a": "1", "sub_id_b": "2"})
    rows = [
        _row("1", "FAIN, RICHARD", "RICHARD", "FAIN", "MIAMI", "FL", "33156", "1 BAY RD", employer="RCL"),
        _row("2", "FAIN, RICHARD", "RICHARD", "FAIN", "BOONE", "NC", "28607", "2 HILL RD", employer="RCL CRUISES"),
        _row("3", "FAIN, RICHARD", "RICHARD", "FAIN", "AUSTIN", "TX", "73301", "3 OAK ST", employer="DELL"),
    ]
    donor_keys = _identify(rows, reviewed)["donor_key"].tolist()
    assert donor_keys[0] == donor_keys[1]
    assert donor_keys[2] != donor_keys[0]
    assert len(set(_identify(rows)["donor_key"])) == 3


def test_a_reviewed_donor_name_is_shown_on_all_the_filings_of_its_donor():

    df = pd.DataFrame(
        {
            "sub_id": ["1", "2", "3"],
            "entity_type": ["INDIVIDUAL", "INDIVIDUAL", "INDIVIDUAL"],
            "donor_key": ["a", "a", "b"],
            "contributor_name": ["WEINGARTEN, JOEL", "WEINGARTEN, YOEL", "WEINGARTEN, YOEL"],
            "contributor_first_name": ["JOEL", "YOEL", "YOEL"],
            "contributor_last_name": ["WEINGARTEN"] * 3,
        }
    )
    donor_names.name_donors(df, df["donor_key"], {"2": "WEINGARTEN, JOEL"})
    assert df["contributor_name"].tolist() == ["WEINGARTEN, JOEL", "WEINGARTEN, JOEL", "WEINGARTEN, YOEL"]
    assert df["contributor_first_name"].tolist() == ["JOEL", "JOEL", "YOEL"]


def test_a_donor_name_rule_needs_one_row_per_filing_and_a_name_with_one_comma():
    joel = {"action": "donor_name", "anchor_sub_id": "1", "canonical_name": "WEINGARTEN, JOEL"}
    assert rule_rows.identity_rules(joel).donor_names == {"1": "WEINGARTEN, JOEL"}
    with pytest.raises(ValueError, match="line 3 decides the case of line 2 again"):
        rule_rows.identity_rules(joel, joel | {"canonical_name": "WEINGARTEN, YOEL"})
    with pytest.raises(ValueError, match="names no LAST, FIRST"):
        rule_rows.identity_rules(joel | {"canonical_name": "JOEL WEINGARTEN"})


def _two_cities(street_b="2 OAK ST", zip_b="91436", employer_b=None):
    """Return one retired name filed in two cities."""
    retired = {"employer": None, "occupation": "RETIRED"}
    rows = [
        _row("601", "QUILLBERG, ROCHELLE", "ROCHELLE", "QUILLBERG", "ENCINO", "CA", "91316", "1 ELM ST", **retired),
        _row(
            "602",
            "QUILLBERG, ROCHELLE",
            "ROCHELLE",
            "QUILLBERG",
            "WOODLAND HILLS",
            "CA",
            zip_b,
            street_b,
            employer=employer_b,
            occupation="RETIRED" if employer_b is None else "ATTORNEY",
        ),
    ]
    for row in rows:
        row["occupation_category"] = "RETIRED"
    return rows


def test_a_rare_name_in_one_state_without_proof_stays_two_donors_and_is_proposed():
    df, unproven = phases.identify_donors(pd.DataFrame(_two_cities()), keys.IdentityRules(), {})
    donor_keys = _keys(df)
    assert donor_keys["601"] != donor_keys["602"]
    assert unproven == [("601", "602")]


def test_a_shared_street_joins_two_cities():
    donor_keys = _keys(_identify(_two_cities(street_b="1 ELM ST")))
    assert donor_keys["601"] == donor_keys["602"]


def test_a_shared_zip5_joins_two_cities():
    donor_keys = _keys(_identify(_two_cities(zip_b="91316")))
    assert donor_keys["601"] == donor_keys["602"]


def test_a_shared_employer_joins_two_cities():
    rows = _two_cities(employer_b="ACME LLP")
    rows[0].update(contributor_employer="ACME LLP", contributor_occupation="ATTORNEY")
    for row in rows:
        row["occupation_category"] = "LEGAL"
    donor_keys = _keys(_identify(rows))
    assert donor_keys["601"] == donor_keys["602"]


def test_a_reviewed_merge_keys_row_joins_a_pair_without_proof():
    apart = _keys(_identify(_two_cities()))
    assert apart["601"] != apart["602"]
    merge = rule_rows.identity_rules({"action": "merge_keys", "sub_id_a": "601", "sub_id_b": "602"})
    donor_keys = _keys(_identify(_two_cities(), merge))
    assert donor_keys["601"] == donor_keys["602"]


def test_a_proposed_merge_keys_row_joins_nobody_and_is_listed_with_its_evidence():
    proposal = {
        "action": "merge_keys",
        "sub_id_a": "601",
        "sub_id_b": "602",
        "review_status": "proposed",
        "evidence": "one firm's page names both homes",
        "source": "proposed by a reader, not yet read by the owner",
    }
    reviewed_rules = rule_rows.identity_rules(proposal)
    assert reviewed_rules.merges == ()
    df = _identify(_two_cities(), reviewed_rules)
    assert df.loc[df["sub_id"].eq("601"), "donor_key"].item() != df.loc[df["sub_id"].eq("602"), "donor_key"].item()
    report = _proposals(_two_cities(), reviewed_rules)
    assert report["kind"].tolist() == ["proposed_merge"]
    assert report.iloc[0]["evidence"] == "one firm's page names both homes"


def test_only_a_merge_keys_row_can_be_proposed():
    with pytest.raises(ValueError, match="only a merge_keys row"):
        rule_rows.identity_rules({"action": "hold", "sub_id": "601", "group": "G", "review_status": "proposed"})


def test_identity_proposals_list_both_sides_and_the_distance_between_homes():
    cache = {
        "1 ELM ST|ENCINO|CA|91316": {"lat": 34.16, "lng": -118.50, "source": "census"},
        "2 OAK ST|WOODLAND HILLS|CA|91436": {"lat": 34.16, "lng": -118.60, "source": "census"},
    }
    report = _proposals(_two_cities(), cache=cache)
    assert len(report) == 1
    row = report.iloc[0]
    assert row["kind"] == "no_shared_proof"
    assert {row["cities_a"], row["cities_b"]} == {"ENCINO", "WOODLAND HILLS"}
    assert row["money"] == 200.0
    assert 9 < row["distance_km"] < 10


def test_one_name_in_one_city_in_two_zips_without_proof_is_two_donors_and_is_listed():
    rows = [
        _row("701", "SMITH, JOHN", "JOHN", "SMITH", "NEW YORK", "NY", "10017", "535 5TH AVE", employer="LM ZARNOW CO"),
        _row("702", "SMITH, JOHN", "JOHN", "SMITH", "NEW YORK", "NY", "10018", "1359 BROADWAY", employer="LMZ"),
    ]
    assert _identify(rows)["donor_key"].nunique() == 2
    report = _proposals(rows)
    assert report["kind"].tolist() == ["no_shared_proof"]
    assert pd.isna(report.iloc[0]["distance_km"])
    separate_rules = rule_rows.identity_rules(
        {
            "action": "separate",
            "name_a": "SMITH, JOHN",
            "name_b": "SMITH, JOHN",
            "city_a": "NEW YORK",
            "state_a": "NY",
            "zip_a": "10017",
            "city_b": "NEW YORK",
            "state_b": "NY",
            "zip_b": "10018",
        }
    )
    assert _proposals(rows, separate_rules).empty


def test_an_employer_in_two_states_with_no_state_in_common_is_no_proof_and_is_listed():
    rows = [
        _row("711", "ROSEN, DAVID", "DAVID", "ROSEN", "CARMEL", "IN", "46032", "1 ELM ST", employer="AMI"),
        _row("712", "ROSEN, DAVID", "DAVID", "ROSEN", "GLENCOE", "IL", "60022", "2 OAK ST", employer="AMI"),
    ]
    assert _identify(rows)["donor_key"].nunique() == 2
    report = _proposals(rows)
    assert report[["kind", "evidence"]].to_numpy().tolist() == [["proof_refused", "one employer, no state in common"]]
    merge = rule_rows.identity_rules({"action": "merge_keys", "sub_id_a": "711", "sub_id_b": "712"})
    assert len(set(_identify(rows, merge)["donor_key"])) == 1


def test_one_zip5_with_two_first_names_at_two_streets_is_no_proof():
    rows = [
        _row("751", "GREGORY, RON", "RON", "GREGORY", "PALM DESERT", "CA", "92260", "1 PINYON ST", employer=None),
        _row("752", "GREGORY, RONALD", "RONALD", "GREGORY", "PALM DESERT", "CA", "92260", "2 ALESSANDRO DR"),
    ]
    donor_keys = _keys(_identify(rows))
    assert donor_keys["751"] != donor_keys["752"]
    rows[0].update(contributor_name="GREGORY, RONALD A", contributor_first_name="RONALD A")
    donor_keys = _keys(_identify(rows))
    assert donor_keys["751"] == donor_keys["752"]


def test_two_different_middle_initials_at_one_employer_in_two_states_stay_two_donors():
    rows = [
        _row("721", "COHEN, DAVID A", "DAVID A", "COHEN", "CARMEL", "IN", "46032", "1 ELM ST", employer="AMI"),
        _row("722", "COHEN, DAVID S", "DAVID S", "COHEN", "GLENCOE", "IL", "60022", "2 OAK ST", employer="AMI"),
    ]
    donor_keys = _keys(_identify(rows))
    assert donor_keys["721"] != donor_keys["722"]


def test_one_name_in_one_zip_is_one_donor_and_a_filing_with_no_zip_joins_only_on_proof():
    rows = [
        _row("711", "ZARNOW, LEE", "LEE", "ZARNOW", "NEW YORK", "NY", "10017", "535 5TH AVE", employer="LM ZARNOW CO"),
        _row("712", "ZARNOW, LEE", "LEE", "ZARNOW", "NEW YORK", "NY", "10017", "1359 BROADWAY", employer="LMZ"),
        _row("713", "ZARNOW, LEE", "LEE", "ZARNOW", "NEW YORK", "NY", "", "9 WALL ST", employer="OTHER CO"),
    ]
    donor_keys = _keys(_identify(rows))
    assert donor_keys["711"] == donor_keys["712"]
    assert donor_keys["713"] != donor_keys["711"]


@pytest.mark.parametrize("reverse", [False, True])
def test_a_separate_row_on_the_second_city_of_one_zip_holds_in_either_row_order(reverse):
    rows = [
        _row("721", "ZARNOW, LEE", "LEE", "ZARNOW", "NEWTON", "MA", "02459", "1 ELM ST"),
        _row("722", "ZARNOW, LEE", "LEE", "ZARNOW", "NEWTON CENTER", "MA", "02459", "1 ELM ST"),
        _row("723", "ZARNOW, LEE", "LEE", "ZARNOW", "BOSTON", "MA", "02116", "9 PARK ST"),
    ]
    if reverse:
        rows.reverse()
    donor_keys = _keys(_identify(rows))
    assert donor_keys["721"] == donor_keys["722"] == donor_keys["723"]
    separate = rule_rows.identity_rules(
        {
            "action": "separate",
            "name_a": "ZARNOW, LEE",
            "name_b": "ZARNOW, LEE",
            "city_a": "NEWTON CENTER",
            "state_a": "MA",
            "city_b": "BOSTON",
            "state_b": "MA",
        }
    )
    donor_keys = _keys(_identify(rows, separate))
    assert donor_keys["721"] == donor_keys["722"] != donor_keys["723"]


@pytest.mark.parametrize("reverse", [False, True])
def test_a_profile_linked_to_both_sides_of_a_separate_row_joins_the_side_of_the_stronger_proof(reverse):
    rows = [
        _row("741", "WEINBERG, BARBARA ANN", "BARBARA", "WEINBERG", "LOS ANGELES", "CA", "90024", "1094 WILSHIRE BLVD"),
        _row(
            "742", "WEINBERG, BARBARA ANNE", "BARBARA", "WEINBERG", "LOS ANGELES", "CA", "90024", "10940 WILSHIRE BLVD"
        ),
        _row("743", "WEINBERG, BARBARA", "BARBARA", "WEINBERG", "LOS ANGELES", "CA", "90024", "10940 WILSHIRE BLVD"),
    ]
    if reverse:
        rows.reverse()
    separate = rule_rows.identity_rules(
        {"action": "separate", "name_a": "WEINBERG, BARBARA", "name_b": "WEINBERG, BARBARA ANN"}
    )
    donor_keys = _keys(_identify(rows, separate))
    assert donor_keys["742"] == donor_keys["743"] != donor_keys["741"]


def test_a_hyphenated_surname_that_extends_another_joins_it_on_the_same_street():
    filings = [
        ("731", "ER-KOHEN", "90403", "1029 24TH ST"),
        ("732", "ER-KOHEN-HURWITZ", "90403", "1029 24TH ST"),
        ("733", "ER-KOHEN-HURWITZ", "90402", "709 10TH ST"),
    ]
    rows = [
        _row(sub_id, f"{last}, ARIELLA", "ARIELLA", last, "SANTA MONICA", "CA", zip5, street, employer=None)
        for sub_id, last, zip5, street in filings
    ]
    donor_keys = _keys(_identify(rows))
    assert donor_keys["731"] == donor_keys["732"]
    assert donor_keys["733"] != donor_keys["731"]


def test_proof_is_one_definition_a_street_a_zip5_or_an_employer_that_names_a_company():

    def filings(street, zip_code, employer, state="NY"):
        """Return two filings at these places."""
        filing = {"contributor_street_1": [street], "contributor_zip": [zip_code], "contributor_employer": [employer]}
        return pd.DataFrame(filing | {"contributor_state": [state], "contributor_name": ["DOE, JANE"]})

    home = filings("1 MAIN ST", "10001", "")
    assert proof.share_proof(proof.collect_proof(home), proof.collect_proof(filings("1 MAIN ST", "90210", "")))
    assert proof.share_proof(proof.collect_proof(home), proof.collect_proof(filings("2 OAK AVE", "10001", "")))
    assert not proof.share_proof(proof.collect_proof(home), proof.collect_proof(filings("2 OAK AVE", "90210", "")))
    acme = filings("2 OAK AVE", "90210", "ACME LLC")
    assert proof.share_proof(proof.collect_proof(acme), proof.collect_proof(filings("3 ELM RD", "60601", "ACME")))
    assert not proof.share_proof(
        proof.collect_proof(acme), proof.collect_proof(filings("3 ELM RD", "60601", "ACME", "IL"))
    )


def test_l_before_a_vowel_is_part_of_the_surname():

    assert donor_names._choose_surname(["L ESPERANCE"], ["JOHN"]) == ("L ESPERANCE", "")
    assert donor_names._choose_surname(["L SMITH"], ["JOHN"]) == ("SMITH", "L")
    assert donor_names._choose_surname(["O NEIL"], ["JOHN"]) == ("O NEIL", "")


def test_a_merge_keys_row_gives_no_committee_name():
    with pytest.raises(ValueError, match="canonical_name"):
        rule_rows.identity_rules(
            {"action": "merge_keys", "sub_id_a": "1", "sub_id_b": "2", "canonical_name": "SCHIFF FOR SENATE"}
        )
