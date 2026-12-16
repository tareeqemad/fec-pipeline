"""Tests of donor matching: keys, matching phases, holds and the name each donor gets."""

import pandas as pd
import pytest

from fec.match.keys import IdentityRules
from fec.match.phases import identify_donors
from tests.rule_rows import identity_rules


def _row(sub_id, name, first, last, city, state, zip5, street, employer="ACME LLP", occupation="ATTORNEY"):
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


def _identify(rows, rules=None):
    return identify_donors(pd.DataFrame(rows), rules or IdentityRules())


def _keys(df):
    return dict(zip(df["sub_id"], df["donor_key"]))


def test_same_donor_gets_one_key():
    keys = _keys(_identify(OLD_ROWS + NEW_ROWS))
    assert keys["101"] == keys["102"] == keys["201"]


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
    keys = _keys(_identify(rows))
    assert keys["501"] != keys["502"]


def test_keys_stay_with_their_filings_across_runs():
    from fec.match.keys import keep_earlier_keys

    df = pd.DataFrame(
        {
            "sub_id": ["1", "2", "3", "4", "5", "6"],
            "entity_type": ["INDIVIDUAL"] * 6,
            "donor_key": ["new-a", "new-a", "new-a", "new-b", "new-b", "new-c"],
        }
    )
    # 1-3 were one donor, 4-5 another; 6 is new; the old donor split from 3.
    earlier = {"1": "old-a", "2": "old-a", "3": "old-x", "4": "old-b", "5": "old-a"}
    lost = keep_earlier_keys(df, earlier, skip=pd.Series(False, index=df.index))
    assert df["donor_key"].tolist() == ["old-a", "old-a", "old-a", "old-b", "old-b", "new-c"]
    assert lost == ["old-x"]


def test_a_nickname_row_matches_a_short_first_name_on_proof():
    # TIM / TIMOTHY (a nickname row) at one street are one donor; with no shared proof they stay apart.
    rows = [
        _row("601", "WULIGER, TIMOTHY", "TIMOTHY", "WULIGER", "SOLON", "OH", "44139", "7 OAK LN"),
        _row("602", "WULIGER, TIM", "TIM", "WULIGER", "SOLON", "OH", "44139", "7 OAK LN"),
        _row("603", "WULIGER, TIM", "TIM", "WULIGER", "AUSTIN", "TX", "78701", "90 ELM ST", employer="DELL"),
    ]
    keys = _keys(_identify(rows))
    assert keys["601"] == keys["602"] != keys["603"]


def test_a_short_form_with_no_nickname_row_matches_neither_long_name():
    # MARI beside MARIANNE and MARISOL names nobody in particular: no row reads it, and the other first names
    # filed with the surname are not counted.
    rows = [
        _row("611", "HALE, MARIANNE", "MARIANNE", "HALE", "SOLON", "OH", "44139", "7 OAK LN"),
        _row("612", "HALE, MARISOL", "MARISOL", "HALE", "SOLON", "OH", "44139", "7 OAK LN"),
        _row("613", "HALE, MARI", "MARI", "HALE", "SOLON", "OH", "44139", "7 OAK LN"),
    ]
    keys = _keys(_identify(rows))
    assert len({keys["611"], keys["612"], keys["613"]}) == 3


def test_same_words_in_another_order_are_one_name():
    place = ("BAL HARBOUR", "FL", "33154", "10201 COLLINS AVE")
    rows = [
        _row("621", "GAHFI, ALBERT", "ALBERT", "GAHFI", *place),
        _row("622", "GAHFI, MENACHEM ALBERT", "MENACHEM ALBERT", "GAHFI", *place),
        _row("623", "GAHFI, ALBERT MENACHEM", "ALBERT MENACHEM", "GAHFI", *place),
        _row("624", "FARAHI, DAVID-JACQUES", "DAVID-JACQUES", "FARAHI", "DENVER", "CO", "80206", "373 GARFIELD ST"),
        _row("625", "FARAHI, DAVID JACQUES", "DAVID JACQUES", "FARAHI", "DENVER", "CO", "80206", "373 GARFIELD ST"),
    ]
    keys = _keys(_identify(rows))
    assert keys["621"] == keys["622"] == keys["623"]
    assert keys["624"] == keys["625"]


def test_held_filing_takes_no_part_in_matching():
    # A reviewed hold keeps a filing outside the donor its name and street would join.
    held = identity_rules({"action": "hold", "sub_id": "633", "group": "GOLDSTEIN, RICHARD | unproven"})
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


def test_a_donor_gets_one_surname_and_the_fullest_given_name():
    from collections import Counter

    from fec.match.names import donor_names

    def names(filed, rare=frozenset()):
        firsts, lasts = [f for f, _ in filed], [last for _, last in filed]
        # No other donor files these first names: everyone's count is this donor's own.
        everywhere = Counter(first.split()[0] for first in firsts)
        surname, given = donor_names(lasts, firsts, rare, everywhere)
        return surname, sorted({given_name or "" for given_name in given})

    # the full name over the nickname, then a rare slip
    assert names([("MATT", "ENGEL")] * 3 + [("MATTHEW", "ENGEL")]) == ("ENGEL", ["MATTHEW"])
    assert names([("ZIPORA", "ARISON")] * 5 + [("ZIPORAH", "ARISON")], frozenset({"ZIPORAH"})) == ("ARISON", ["ZIPORA"])
    assert names([("STEVE", "FEIN")] * 3 + [("STEVEN", "FEIN")]) == ("FEIN", ["STEVEN"])  # a common name is no slip
    # a name hardly anyone files, with letters added after the usual one, is a slip of it
    assert names([("ALAN", "SCHWARTZ")] * 5 + [("ALANAN", "SCHWARTZ")], frozenset({"ALANAN"})) == ("SCHWARTZ", ["ALAN"])
    assert names([("ROD", "LOEWENTHAL")] * 5 + [("RODDY", "LOEWENTHAL")], frozenset({"RODDY"})) == (
        "LOEWENTHAL",
        ["ROD"],
    )
    assert names([("HAL", "TARR")] * 5 + [("HALLEY", "TARR")], frozenset({"HALLEY"})) == ("TARR", ["HALLEY"])
    # a rare name with letters added in front is still a slip
    filed = [("ITZHAK", "EZRATTI")] * 8 + [("ITCHKO", "EZRATTI")] * 5 + [("ITITCHKO", "EZRATTI")]
    assert "ITITCHKO" not in names(filed, frozenset({"ITITCHKO"}))[1]
    # a fuller form filed less often is no slip; letters added inside a name filed more often are
    assert names([("ELIE", "GORDIS")] * 2 + [("ELIHU", "GORDIS")]) == ("GORDIS", ["ELIHU"])
    assert names([("BASHEVA", "GOLDBERG")] * 29 + [("BASAHEVA", "GOLDBERG")] * 3) == ("GOLDBERG", ["BASHEVA"])
    assert names([("ITZHAK", "EZRATTI")] * 8 + [("ITCHKO", "EZRATTI")] * 5 + [("ITITCHKO", "EZRATTI")]) == (
        "EZRATTI",
        ["ITZHAK"],
    )
    assert names([("ALIZA", "GUREN")] * 3 + [("ALIZA KARNEY", "GUREN"), ("ALIZA", "KARNEY GUREN")]) == (
        "GUREN",
        ["ALIZA KARNEY"],
    )
    assert names([("JILL", "HARMATZ SANDERS")] * 3 + [("JILL", "SANDERS")]) == ("HARMATZ SANDERS", ["JILL"])
    assert names([("RICHARD", "A FREEDMAN")]) == ("FREEDMAN", ["RICHARD A"])  # an initial in the surname box
    assert names([("JOSH KRAFT", "KRAFT"), ("JOSH", "KRAFT")]) == ("KRAFT", ["JOSH"])  # the surname typed twice
    assert names([("EPHRAIM", "WERNICK")] * 3 + [("EPHRAIM (FRY)", "WERNICK"), ("EPHRAIM FRY", "WERNICK")]) == (
        "WERNICK",
        ["EPHRAIM"],
    )
    assert names([("P R", "ZITELMAN")] * 2 + [("P RICHARD", "ZITELMAN")]) == ("ZITELMAN", ["P RICHARD"])
    # a middle or maiden name the donor files often is shown on all their filings
    assert names([("PAMELA", "WAGONER")] * 4 + [("PAMELA KAUFMAN", "WAGONER")] * 3) == ("WAGONER", ["PAMELA KAUFMAN"])
    # filed once or twice it can be a slip or a second person: a reviewed donor_name row decides
    assert names([("CARLOS", "MICHAN")] * 19 + [("CARLOS DAVID", "MICHAN")] * 2) == (
        "MICHAN",
        ["CARLOS", "CARLOS DAVID"],
    )
    # two fuller forms do not say which is right
    filed = [("EILEEN", "WESLEY")] * 2 + [("EILEEN GLASSEE", "WESLEY")] * 3 + [("EILEEN GLASSER", "WESLEY")] * 3
    assert names(filed) == ("WESLEY", ["EILEEN", "EILEEN GLASSEE", "EILEEN GLASSER"])
    # an initial the donor files is not written over by another middle name
    assert names([("JOHN M", "STONE")] * 4 + [("JOHN PAUL", "STONE")] * 3) == ("STONE", ["JOHN M", "JOHN PAUL"])
    # nor is the added word a name the donor also files alone: that filing names two people
    filed = [("MARGERY", "GOTTESMAN")] * 2 + [("MARGERY ARCHIE", "GOTTESMAN")] * 3 + [("ARCHIE", "GOTTESMAN")]
    assert names(filed) == ("GOTTESMAN", ["ARCHIE", "MARGERY", "MARGERY ARCHIE"])
    # another given name under the same donor keeps its own: a spouse on a joint account
    assert names([("MARGERY", "GOTTESMAN")] * 2 + [("ARCHIE", "GOTTESMAN")]) == ("GOTTESMAN", ["ARCHIE", "MARGERY"])


def test_a_reviewed_merge_joins_the_donors_of_its_two_filings_only():
    reviewed = identity_rules({"action": "merge_keys", "sub_id_a": "1", "sub_id_b": "2"})
    rows = [
        _row(1, "FAIN, RICHARD", "RICHARD", "FAIN", "MIAMI", "FL", "33156", "1 BAY RD", employer="RCL"),
        _row(2, "FAIN, RICHARD", "RICHARD", "FAIN", "BOONE", "NC", "28607", "2 HILL RD", employer="RCL CRUISES"),
        _row(3, "FAIN, RICHARD", "RICHARD", "FAIN", "AUSTIN", "TX", "73301", "3 OAK ST", employer="DELL"),
    ]
    keys = _identify(rows, reviewed)["donor_key"].tolist()
    assert keys[0] == keys[1]
    assert keys[2] != keys[0]
    # Without the row the two homes share no proof and stay two donors.
    assert len(set(_identify(rows)["donor_key"])) == 3


def test_a_reviewed_donor_name_is_shown_on_all_the_filings_of_its_donor():
    from fec.match import names as donor_names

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
    # The row names filing 2: its donor is a.
    donor_names.name_donors(df, {"2": "WEINGARTEN, JOEL"})
    assert df["contributor_name"].tolist() == ["WEINGARTEN, JOEL", "WEINGARTEN, JOEL", "WEINGARTEN, YOEL"]
    assert df["contributor_first_name"].tolist() == ["JOEL", "JOEL", "YOEL"]


def test_a_donor_name_rule_needs_one_row_per_filing_and_a_name_with_one_comma():
    joel = {"action": "donor_name", "anchor_sub_id": "1", "canonical_name": "WEINGARTEN, JOEL"}
    assert identity_rules(joel).donor_names == {"1": "WEINGARTEN, JOEL"}
    with pytest.raises(ValueError, match="line 3 decides the case of line 2 again"):
        identity_rules(joel, joel | {"canonical_name": "WEINGARTEN, YOEL"})
    with pytest.raises(ValueError, match="names no LAST, FIRST"):
        identity_rules(joel | {"canonical_name": "JOEL WEINGARTEN"})


# No join without proof (the owner, 2026-12-14): a shared street, ZIP5 or employer, else a proposal for review.
def _two_cities(street_b="2 OAK ST", zip_b="91436", employer_b=None):
    # A retired filer: the work reader leaves no company in the employer box.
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
    df = _identify(_two_cities())
    keys = _keys(df)
    assert keys["601"] != keys["602"]
    assert set(df["_unproven_with"]) == {"602", ""}


def test_a_shared_street_joins_two_cities():
    keys = _keys(_identify(_two_cities(street_b="1 ELM ST")))
    assert keys["601"] == keys["602"]


def test_a_shared_zip5_joins_two_cities():
    keys = _keys(_identify(_two_cities(zip_b="91316")))
    assert keys["601"] == keys["602"]


def test_a_shared_employer_joins_two_cities():
    rows = _two_cities(employer_b="ACME LLP")
    rows[0].update(contributor_employer="ACME LLP", contributor_occupation="ATTORNEY")
    for row in rows:
        row["occupation_category"] = "LEGAL"
    keys = _keys(_identify(rows))
    assert keys["601"] == keys["602"]


def test_a_reviewed_merge_keys_row_joins_a_pair_without_proof():
    apart = _keys(_identify(_two_cities()))
    assert apart["601"] != apart["602"]
    merge = identity_rules({"action": "merge_keys", "sub_id_a": "601", "sub_id_b": "602"})
    keys = _keys(_identify(_two_cities(), merge))
    assert keys["601"] == keys["602"]


def test_a_proposed_merge_keys_row_joins_nobody_and_is_listed_with_its_evidence():
    from fec.match.proof import identity_proposals

    proposal = {
        "action": "merge_keys",
        "sub_id_a": "601",
        "sub_id_b": "602",
        "review_status": "proposed",
        "evidence": "one firm's page names both homes",
        "source": "proposed by a reader, not yet read by the owner",
    }
    rules = identity_rules(proposal)
    assert rules.merges == ()
    df = _identify(_two_cities(), rules)
    assert df.loc[df["sub_id"].eq("601"), "donor_key"].item() != df.loc[df["sub_id"].eq("602"), "donor_key"].item()
    df["identity_status"] = "confirmed"
    report = identity_proposals(df, {}, rules)
    # The pair is listed once, as the proposal, with what the reader found.
    assert report["kind"].tolist() == ["proposed_merge"]
    assert report.iloc[0]["evidence"] == "one firm's page names both homes"


def test_only_a_merge_keys_row_can_be_proposed():
    with pytest.raises(ValueError, match="only a merge_keys row"):
        identity_rules({"action": "hold", "sub_id": "601", "group": "G", "review_status": "proposed"})


def test_identity_proposals_list_both_sides_and_the_distance_between_homes():
    from fec.match.proof import identity_proposals

    df = _identify(_two_cities())
    df["identity_status"] = "confirmed"
    cache = {
        "1 ELM ST|ENCINO|CA|91316": {"lat": 34.16, "lng": -118.50, "source": "census"},
        "2 OAK ST|WOODLAND HILLS|CA|91436": {"lat": 34.16, "lng": -118.60, "source": "census"},
    }
    report = identity_proposals(df, cache, IdentityRules())
    assert len(report) == 1
    row = report.iloc[0]
    assert row["kind"] == "no_shared_proof"
    assert {row["cities_a"], row["cities_b"]} == {"ENCINO", "WOODLAND HILLS"}
    assert row["money"] == 200.0
    assert 9 < row["distance_km"] < 10


def test_one_name_in_one_city_in_two_zips_without_proof_is_two_donors_and_is_listed():
    from fec.match.proof import identity_proposals

    rows = [
        _row("701", "SMITH, JOHN", "JOHN", "SMITH", "NEW YORK", "NY", "10017", "535 5TH AVE", employer="LM ZARNOW CO"),
        _row("702", "SMITH, JOHN", "JOHN", "SMITH", "NEW YORK", "NY", "10018", "1359 BROADWAY", employer="LMZ"),
    ]
    df = _identify(rows)
    df["identity_status"] = "confirmed"
    # A profile is one name in one ZIP5: the city alone proves nothing.
    assert df["donor_key"].nunique() == 2
    report = identity_proposals(df, {}, IdentityRules())
    assert report["kind"].tolist() == ["no_shared_proof"]
    assert pd.isna(report.iloc[0]["distance_km"])
    # A separate row records that the two were read apart: the pair is no longer listed.
    separate_rules = identity_rules(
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
    df = _identify(rows, separate_rules)
    df["identity_status"] = "confirmed"
    assert identity_proposals(df, {}, separate_rules).empty


def test_an_employer_in_two_states_with_no_state_in_common_is_no_proof_and_is_listed():
    from fec.match.proof import identity_proposals

    rows = [
        _row("711", "ROSEN, DAVID", "DAVID", "ROSEN", "CARMEL", "IN", "46032", "1 ELM ST", employer="AMI"),
        _row("712", "ROSEN, DAVID", "DAVID", "ROSEN", "GLENCOE", "IL", "60022", "2 OAK ST", employer="AMI"),
    ]
    df = _identify(rows)
    df["identity_status"] = "confirmed"
    assert df["donor_key"].nunique() == 2
    report = identity_proposals(df, {}, IdentityRules())
    assert report[["kind", "evidence"]].values.tolist() == [["proof_refused", "one employer, no state in common"]]
    merge = identity_rules({"action": "merge_keys", "sub_id_a": "711", "sub_id_b": "712"})
    assert _identify(rows, merge)["donor_key"].nunique() == 1


def test_one_zip5_with_two_first_names_at_two_streets_is_no_proof():
    rows = [
        _row("751", "GREGORY, RON", "RON", "GREGORY", "PALM DESERT", "CA", "92260", "1 PINYON ST", employer=None),
        _row("752", "GREGORY, RONALD", "RONALD", "GREGORY", "PALM DESERT", "CA", "92260", "2 ALESSANDRO DR"),
    ]
    keys = _keys(_identify(rows))
    assert keys["751"] != keys["752"]
    rows[0].update(contributor_name="GREGORY, RONALD A", contributor_first_name="RONALD A")
    keys = _keys(_identify(rows))
    assert keys["751"] == keys["752"]


def test_two_different_middle_initials_at_one_employer_in_two_states_stay_two_donors():
    rows = [
        _row("721", "COHEN, DAVID A", "DAVID A", "COHEN", "CARMEL", "IN", "46032", "1 ELM ST", employer="AMI"),
        _row("722", "COHEN, DAVID S", "DAVID S", "COHEN", "GLENCOE", "IL", "60022", "2 OAK ST", employer="AMI"),
    ]
    keys = _keys(_identify(rows))
    assert keys["721"] != keys["722"]


def test_one_name_in_one_zip_is_one_donor_and_a_filing_with_no_zip_joins_only_on_proof():
    rows = [
        _row("711", "ZARNOW, LEE", "LEE", "ZARNOW", "NEW YORK", "NY", "10017", "535 5TH AVE", employer="LM ZARNOW CO"),
        _row("712", "ZARNOW, LEE", "LEE", "ZARNOW", "NEW YORK", "NY", "10017", "1359 BROADWAY", employer="LMZ"),
        _row("713", "ZARNOW, LEE", "LEE", "ZARNOW", "NEW YORK", "NY", "", "9 WALL ST", employer="OTHER CO"),
    ]
    keys = _keys(_identify(rows))
    assert keys["711"] == keys["712"]
    assert keys["713"] != keys["711"]


@pytest.mark.parametrize("reverse", [False, True])
def test_a_separate_row_on_the_second_city_of_one_zip_holds_in_either_row_order(reverse):
    # One ZIP5 holds filings under two city names: the profile keeps both, so a separate row on either holds.
    rows = [
        _row("721", "ZARNOW, LEE", "LEE", "ZARNOW", "NEWTON", "MA", "02459", "1 ELM ST"),
        _row("722", "ZARNOW, LEE", "LEE", "ZARNOW", "NEWTON CENTER", "MA", "02459", "1 ELM ST"),
        _row("723", "ZARNOW, LEE", "LEE", "ZARNOW", "BOSTON", "MA", "02116", "9 PARK ST"),
    ]
    if reverse:
        rows.reverse()
    keys = _keys(_identify(rows))
    assert keys["721"] == keys["722"] == keys["723"]  # the shared employer joins them without the row
    separate = identity_rules(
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
    keys = _keys(_identify(rows, separate))
    assert keys["721"] == keys["722"] != keys["723"]


@pytest.mark.parametrize("reverse", [False, True])
def test_a_profile_linked_to_both_sides_of_a_separate_row_joins_the_side_of_the_stronger_proof(reverse):
    # WEINBERG (2026-12-16): BARBARA ANNE shares a street with BARBARA and only a ZIP5 with BARBARA ANN, whom a
    # separate row keeps apart from BARBARA. The street decides her side, in either row order.
    rows = [
        _row("741", "WEINBERG, BARBARA ANN", "BARBARA", "WEINBERG", "LOS ANGELES", "CA", "90024", "1094 WILSHIRE BLVD"),
        _row(
            "742", "WEINBERG, BARBARA ANNE", "BARBARA", "WEINBERG", "LOS ANGELES", "CA", "90024", "10940 WILSHIRE BLVD"
        ),
        _row("743", "WEINBERG, BARBARA", "BARBARA", "WEINBERG", "LOS ANGELES", "CA", "90024", "10940 WILSHIRE BLVD"),
    ]
    if reverse:
        rows.reverse()
    separate = identity_rules({"action": "separate", "name_a": "WEINBERG, BARBARA", "name_b": "WEINBERG, BARBARA ANN"})
    keys = _keys(_identify(rows, separate))
    assert keys["742"] == keys["743"] != keys["741"]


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
    keys = _keys(_identify(rows))
    assert keys["731"] == keys["732"]
    assert keys["733"] != keys["731"]  # another street in another ZIP, and no employer: nothing proves one person


def test_proof_is_one_definition_a_street_a_zip5_or_an_employer_that_names_a_company():
    from fec.match.proof import proof_of_filings, share_proof

    def filings(street, zip_code, employer, state="NY"):
        filing = {"contributor_street_1": [street], "contributor_zip": [zip_code], "contributor_employer": [employer]}
        return pd.DataFrame(filing | {"contributor_state": [state], "contributor_name": ["DOE, JANE"]})

    home = filings("1 MAIN ST", "10001", "")
    assert share_proof(proof_of_filings(home), proof_of_filings(filings("1 MAIN ST", "90210", "")))
    assert share_proof(proof_of_filings(home), proof_of_filings(filings("2 OAK AVE", "10001", "")))
    # No company (the work reader leaves none for SELF-EMPLOYED or RETIRED) proves nothing.
    assert not share_proof(proof_of_filings(home), proof_of_filings(filings("2 OAK AVE", "90210", "")))
    # A legal form apart is one employer, as matching compares it.
    acme = filings("2 OAK AVE", "90210", "ACME LLC")
    assert share_proof(proof_of_filings(acme), proof_of_filings(filings("3 ELM RD", "60601", "ACME")))
    assert not share_proof(proof_of_filings(acme), proof_of_filings(filings("3 ELM RD", "60601", "ACME", "IL")))


def test_l_before_a_vowel_is_part_of_the_surname():
    from fec.match.names import _choose_surname

    # surname_prefix_initials_before_a_vowel: L ESPERANCE is one surname; L SMITH is an initial and SMITH.
    assert _choose_surname(["L ESPERANCE"], ["JOHN"]) == ("L ESPERANCE", "")
    assert _choose_surname(["L SMITH"], ["JOHN"]) == ("SMITH", "L")
    assert _choose_surname(["O NEIL"], ["JOHN"]) == ("O NEIL", "")


def test_a_merge_keys_row_gives_no_committee_name():
    # A committee's name is a name_fix row of identity_rules.csv, read before matching.
    with pytest.raises(ValueError, match="canonical_name"):
        identity_rules(
            {"action": "merge_keys", "sub_id_a": "1", "sub_id_b": "2", "canonical_name": "SCHIFF FOR SENATE"}
        )
