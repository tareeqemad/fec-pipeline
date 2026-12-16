"""Tests of address cleaning: the USPS form and the reviewed address rules."""

from pathlib import Path

import pandas as pd

HOUSE_FILINGS = Path(__file__).parent / "fixtures" / "house_filings.csv"


def test_address_rule_can_clear_the_street(tmp_path):
    from fec.cleaning.addresses import address_rules

    rules = _address_rules(
        tmp_path,
        [
            "CALIFORNIA SUPPLY,CA,90247,[CLEAR],,,,,the street field held a company name,,",
            "1150 KANE CONCOURSE,FL,33154,1150 KANE CONCOURSE,,BAY HARBOR ISLANDS,,,county records,,",
        ],
    )
    df = pd.DataFrame(
        {
            "sub_id": ["1", "2"],
            "contributor_street_1": ["CALIFORNIA SUPPLY", "1150 KANE CONCOURSE"],
            "contributor_street_2": [None, "FL 2"],
            "contributor_city": ["GARDENA", "SURFSIDE"],
            "contributor_state": ["CA", "FL"],
            "contributor_zip": ["90247", "33154"],
        }
    )

    address_rules.apply_address_rules(df, rules)
    assert df["contributor_street_1"].isna().tolist() == [True, False]
    assert df["contributor_city"].tolist() == ["GARDENA", "BAY HARBOR ISLANDS"]


def test_standard_address_follows_usps_with_no_table_of_ours():
    from fec.cleaning.addresses.standard_form import standard_address, standardize_addresses

    def std(street_1, street_2="", city="SAINT LOUIS", zipcode="63141"):
        return standard_address(street_1, street_2, city, "MO", zipcode)[:3]

    assert std("50 EAST 79TH STREET, 16D") == ("50 E 79TH ST", "# 16D", "SAINT LOUIS")
    assert std("123 Town Square Place #515".upper()) == (
        "123 TOWN SQUARE PL",
        "# 515",
        "SAINT LOUIS",
    )  # SQUARE is the name
    assert std("750 SOUTH ST") == ("750 SOUTH ST", "", "SAINT LOUIS")  # SOUTH is the name
    assert std("374 N COAST HIGHWAY 101 SUITE 2") == ("374 N COAST HWY 101", "STE 2", "SAINT LOUIS")
    assert std("9 W 57 ST", "PMB #333") == ("9 W 57TH ST", "PMB 333", "SAINT LOUIS")
    assert std("181 BEACH 137TH STREET")[0] == "181 BEACH 137TH ST"  # BEACH starts the name
    assert std("4910 E MISSION HILL DR")[0] == "4910 E MISSION HILL DR"
    assert std("122 LA PLATA")[0] == "122 LA PLATA"
    assert std("1811 AVENUE V")[0] == std("1811 AVE V")[0] == "1811 AVE V"  # a real type stays one short form
    assert std("123 MAIN ST", "5TH FLOOR") == ("123 MAIN ST", "FL 5", "SAINT LOUIS")
    assert std("P.O. BOX 68033") == ("PO BOX 68033", "", "SAINT LOUIS")
    assert std("C/O RED CURVE SOLUTIONS LLC", "138 CONANT ST STE 401") == (
        "138 CONANT ST",
        "STE 401",
        "SAINT LOUIS",
    )
    assert std("SOMEONE@GMAIL.COM")[0] == ""
    assert std("1 MAIN ST", "# 539")[1] == "# 539"  # a unit is never a place
    assert std("1 MAIN ST", "SAIN MO")[1] == ""  # the city and state cut short
    assert std("22649 SHAKER BLVD SAINT LOUIS MO 631")[0] == "22649 SHAKER BLVD"  # the place typed after the street
    assert std("UNIT 8606 7485 VICTORY LANE")[:2] == ("7485 VICTORY LN", "UNIT 8606")
    assert std("13764RIVOLI DRIVE")[0] == "13764 RIVOLI DR"
    assert std("BOX 137")[0] == "PO BOX 137"
    assert std("1 MAIN ST", city="ST LOUIS")[2] == "SAINT LOUIS"
    assert std("1 MAIN ST", city="ST LOUS")[2] == "SAINT LOUIS"  # one slip, read through the ZIP
    assert std("1 MAIN ST", city="CREVE COEUR")[2] == "CREVE COEUR"  # a USPS name of the ZIP stays
    assert std("1 MAIN ST", city="SPRINGFIELD")[2] == "SPRINGFIELD"  # another city is not rewritten

    df = pd.DataFrame(
        {
            "sub_id": ["1"],
            "contributor_street_1": ["123 East 13th Street Apt 4"],
            "contributor_street_2": [""],
            "contributor_city": ["Anniston"],
            "contributor_state": ["AL"],
            "contributor_zip": ["362011234"],
        }
    )
    standardize_addresses(df)
    assert df.loc[0, ["contributor_street_1", "contributor_street_2"]].tolist() == [
        "123 E 13TH ST",
        "APT 4",
    ]
    once = df.copy()
    standardize_addresses(df)
    pd.testing.assert_frame_equal(df, once)  # the standard form is stable


def _house_filings():
    df = pd.read_csv(HOUSE_FILINGS, dtype=str, keep_default_na=False).set_index("sub_id", drop=False)
    # As geocode.py holds them: numbers, empty where no map placed the address.
    for column in ("latitude", "longitude"):
        df[column] = pd.to_numeric(df[column])
    return df


def test_two_spellings_of_one_street_read_the_same():
    from fec.cleaning.addresses.donor_addresses import street_reading

    same = [
        ("6620 24TH ST N", "6620 NORTH 24TH ST"),
        ("230 W78 ST", "230 W 78TH ST"),
        ("866 E8TH ST", "866 E 8TH ST"),
        ("7904 SEVEN MILE LN", "7904 7 MILE LANE"),
        ("1148 FIFTH AVE", "1148 5TH AVE"),
        ("27 SAINT JAMES DR", "27 ST JAMES DRIVE"),
        ("3626 TIMBERSIDE CIRCLE DR", "3626 TIMBERSIDE CIR DR"),
        ("478 SOUTH PKWY", "478 SOUTH PARKWAY"),
        ("2108 SAWMILL CT", "2108 SAW MILL CT"),
        ("35-11 35TH AVE", "3511 35TH AVE"),
        ("25A HANOVER RD", "25 A HANOVER RD"),
        ("4500 GARMON RD NW", "4500 GARMON RD N W"),
    ]
    for first, second in same:
        assert street_reading(first) == street_reading(second), (first, second)
    apart = [
        ("111 E MERRILL ST", "111 W MERRILL ST"),
        ("21 LADUE ESTATES DR", "21 W LADUE ESTATES DR"),
        ("595 WICKLOW RD", "595 WICKLOW CT"),
        ("2373 BROADWAY", "2373 BRODWAY"),
        ("250 W 81ST ST", "250 W 81"),
        ("35 E 67TH ST", "35 E 68TH ST"),
        # The house number stays apart from the street name, also when a direction stood between them.
        ("200 E 83RD ST", "2008 E 3RD ST"),
        ("150 E 23RD ST", "1502 E 3RD ST"),
        ("533 48TH AVE", "5 33 48TH AVE"),
        ("25 HANOVER RD", "25A HANOVER RD"),
    ]
    for first, second in apart:
        assert street_reading(first) != street_reading(second), (first, second)
    # Without its type: a street filed without the type reads as the same street with it (19539 TULSA).
    assert street_reading("19539 TULSA ST", with_type=False) == street_reading("19539 TULSA")
    assert street_reading("4435 LA PORTALADA DR", with_type=False) == street_reading("4435 LA PORTALADA")


def test_one_donor_house_takes_one_spelling_and_nothing_else_moves():
    from fec.cleaning.addresses.donor_addresses import align_donor_addresses

    df = _house_filings()
    filed = df["contributor_street_1"].copy()
    align_donor_addresses(df)
    street = df["contributor_street_1"]

    assert street[["1", "2", "3"]].eq("6620 24TH ST N").all()
    assert street[["4", "5", "6"]].eq("230 W 78TH ST").all()  # a glued letter never wins, though filed more
    assert street[["7", "8", "9"]].eq("7904 SEVEN MILE LN").all()
    # Two streets, another donor, another ZIP and a held filing keep what was filed.
    unchanged = ["10", "11", "12", "13", "14", "15", "16", "17", "18", "19"]
    assert street[unchanged].eq(filed[unchanged]).all()


def _address_review(df, tmp_path, monkeypatch, left_as_filed=()):
    from fec.geocoding import address_review

    monkeypatch.setattr(address_review, "ADDRESS_REVIEW_CSV", tmp_path / "address_review.csv")
    address_review.write_address_review(df, {}, left_as_filed)
    review = pd.read_csv(tmp_path / "address_review.csv", dtype=str, keep_default_na=False)
    return review[review["reason"].eq("two_streets")]


def test_a_house_under_two_streets_is_listed_with_the_distance_of_its_points(tmp_path, monkeypatch):
    found = _address_review(_house_filings(), tmp_path, monkeypatch).set_index("donor_keys")

    # Before the address pass, the house of a1 is listed too; after it only the two-street houses would remain.
    assert set(found.index) == {"a1", "b2", "c3", "d4", "e5"}
    merrill = found.loc["d4"]
    assert list(merrill[["street", "filings", "other_street", "other_filings"]]) == [
        "111 E MERRILL ST",
        "2",
        "111 W MERRILL ST",
        "1",
    ]
    assert 0.04 < float(merrill["km_apart"]) < 0.06
    assert found.loc["e5", "km_apart"] == ""  # BRODWAY has no map point


def test_one_donor_keeps_the_city_filed_at_each_street_of_one_zip():
    from fec.cleaning.addresses.donor_addresses import align_donor_addresses

    # Hidden Hills and Calabasas share ZIP 91302: the city filed at a street stays with that street.
    df = pd.DataFrame(
        {
            "donor_key": ["k", "k", "k", "m"],
            "contributor_street_1": ["1 SPUR LN", "1 SPUR LN", "2 PARK SORRENTO", "3 BRIDLE PATH"],
            "contributor_street_2": None,
            "contributor_city": ["HIDDEN HILLS", "HIDDEN HILLS", "CALABASAS", "HIDDEN HILLS"],
            "contributor_state": "CA",
            "contributor_zip": "91302",
        }
    )
    align_donor_addresses(df)
    assert df["contributor_city"].tolist() == ["HIDDEN HILLS", "HIDDEN HILLS", "CALABASAS", "HIDDEN HILLS"]


def test_one_house_takes_the_city_usps_gives_its_zip_and_a_street_filed_without_its_type_takes_it():
    from fec.cleaning.addresses.donor_addresses import align_donor_addresses

    # Filed by STRICKLAND FOR WASHINGTON: TACOMA 61 times at 98516, a ZIP of OLYMPIA, filed there 26 times.
    df = pd.DataFrame(
        {
            "donor_key": "k",
            "contributor_street_1": ["4250 MARTIN WAY E", "4250 MARTIN WAY E", "4250 MARTIN WAY E", "103 STANTON"],
            "contributor_street_2": None,
            "contributor_city": ["TACOMA", "TACOMA", "OLYMPIA", "NEWTON"],
            "contributor_state": ["WA", "WA", "WA", "MA"],
            "contributor_zip": ["98516", "98516", "98516", "02466"],
        }
    )
    stanton = df.iloc[[3, 3]].assign(contributor_street_1=["103 STANTON AVE", "103 STANTON AVE"])
    df = pd.concat([df, stanton], ignore_index=True)
    align_donor_addresses(df)
    assert df["contributor_city"].tolist()[:3] == ["OLYMPIA"] * 3
    assert df["contributor_street_1"].tolist()[3:] == ["103 STANTON AVE"] * 3


def test_a_foreign_address_keeps_street_and_city_and_takes_zz_and_no_zip():
    from fec.cleaning.addresses.address_rules import build_address_fixes
    from fec.cleaning.addresses.pipeline import clean_addresses

    filed = pd.DataFrame(
        {
            "sub_id": ["1", "2", "3"],
            "contributor_name": ["ENRICH, POL", "DOE, JANE", "DOE, JOHN"],
            "contributor_first_name": ["POL", "JANE", "JOHN"],
            "contributor_last_name": ["ENRICH", "DOE", "DOE"],
            "entity_type": ["INDIVIDUAL"] * 3,
            "contributor_street_1": ["CALLE DOCTOR FOURQUET 33", "27 VERIDIAN CORPORATE CENTER", "1 Main Street"],
            "contributor_street_2": [None, None, None],
            "contributor_city": ["MADRID", "NASSAU BAHAMAS", "Anniston"],
            "contributor_state": ["IL", "ZZ", "AL"],
            "contributor_zip": ["28012", "00000", "362011234"],
        }
    )
    # Abroad: the filing a foreign row of address_rules.csv names (Madrid, filed with IL), and one filed with ZZ.
    cleaned = clean_addresses(filed.copy(), build_address_fixes([]), frozenset({"1"}))
    assert list(cleaned["contributor_street_1"]) == [
        "CALLE DOCTOR FOURQUET 33",
        "27 VERIDIAN CORPORATE CENTER",
        "1 MAIN ST",
    ]
    assert list(cleaned["contributor_city"]) == ["MADRID", "NASSAU BAHAMAS", "ANNISTON"]
    assert list(cleaned["contributor_state"]) == ["ZZ", "ZZ", "AL"]
    assert cleaned["contributor_zip"].isna().tolist() == [True, True, False]


def test_a_house_pair_read_and_left_as_filed_leaves_the_report(tmp_path, monkeypatch):
    df = pd.DataFrame(
        {
            "sub_id": ["1", "2", "3", "4"],
            "donor_key": ["k", "k", "m", "m"],
            "identity_status": "confirmed",
            "contributor_street_1": ["10 E MAIN ST", "10 W MAIN ST", "5 OAK RD", "5 OAK LN"],
            "contributor_city": "SPRINGFIELD",
            "contributor_state": "IL",
            "contributor_zip": "62701",
            "latitude": None,
            "longitude": None,
        }
    )
    read = (_left_as_filed("1", "10 E MAIN ST", "62701", "10 W MAIN ST", ""),)
    found = _address_review(df, tmp_path, monkeypatch, read)
    assert list(found["donor_keys"]) == ["m"]
    # The place filed most first; at a tie, in alphabetical order (5 OAK LN, then 5 OAK RD).
    assert list(found[["state", "sub_id", "other_sub_id"]].iloc[0]) == ["IL", "4", "3"]


def test_a_house_number_filed_alone_stays_the_house_and_proves_nothing():
    from fec.cleaning.addresses.donor_addresses import house_number
    from fec.cleaning.addresses.standard_form import standard_street
    from fec.geocoding.coordinate_checks import is_street_address
    from fec.matching.proof import proof_of_filings

    # Kept as the street, not read as a unit; listed by its house number; never sent to a map.
    assert standard_street("2655", "", "MINNEAPOLIS", "MN", "55408") == ("2655", "")
    assert house_number("2655") == "2655"
    assert not is_street_address("2655")
    filings = pd.DataFrame({"contributor_street_1": ["2655"], "contributor_zip": [""], "contributor_employer": [""]})
    assert proof_of_filings(filings).streets == frozenset()


def test_a_street_filed_without_its_type_proves_the_same_street_and_two_types_prove_nothing():
    from fec.matching.proof import proof_of_filings, share_street

    def proof(street):
        filing = {"contributor_street_1": [street], "contributor_zip": [""], "contributor_employer": [""]}
        return proof_of_filings(pd.DataFrame(filing))

    # Filed by RABER, SHERRY at 91325 and 91326, and by STROM, CAREY at 90048 and 90049.
    assert share_street(proof("19539 TULSA"), proof("19539 TULSA ST"))
    assert share_street(proof("8631 W THIRD"), proof("8631 W 3RD ST"))
    assert not share_street(proof("595 WICKLOW RD"), proof("595 WICKLOW CT"))


def _left_as_filed(anchor_sub_id, street, zip_code, other_street, other_zip):
    """A left_as_filed row of address_rules.csv: a pair of the house of one filing's donor read and left as filed."""
    return {
        "street": street,
        "city": "",
        "state": "",
        "zip": zip_code,
        "other_street": other_street,
        "other_zip": other_zip,
        "anchor_sub_id": anchor_sub_id,
        "source": "test",
    }


def test_one_street_under_two_zips_is_listed_and_a_reviewed_row_takes_it_off(tmp_path, monkeypatch):
    df = pd.DataFrame(
        {
            "sub_id": ["1", "2", "3"],
            "donor_key": "k",
            "identity_status": "confirmed",
            "contributor_street_1": "203 N MAPLE DR",
            "contributor_city": "BEVERLY HILLS",
            "contributor_state": "CA",
            "contributor_zip": ["90210", "90210", "90211"],
            "latitude": None,
            "longitude": None,
        }
    )
    found = _address_review(df, tmp_path, monkeypatch)
    assert list(found[["zip", "other_zip", "filings", "other_filings"]].iloc[0]) == ["90210", "90211", "2", "1"]
    read = (_left_as_filed("1", "203 N MAPLE DR", "90211", "203 N MAPLE DR", "90210"),)
    assert _address_review(df, tmp_path, monkeypatch, read).empty


def test_a_zip_no_usps_list_gives_the_city_takes_the_house_s_own_zip():
    from fec.cleaning.addresses.donor_addresses import align_donor_addresses

    # Filed by KHODARI, ALBERT: 90310 is no ZIP of BEVERLY HILLS; the ZIP left blank is filled too.
    df = pd.DataFrame(
        {
            "donor_key": "k",
            "contributor_street_1": "203 N MAPLE DR",
            "contributor_street_2": None,
            "contributor_city": "BEVERLY HILLS",
            "contributor_state": "CA",
            "contributor_zip": ["90210", "90210", "90310", None],
        }
    )
    align_donor_addresses(df)
    assert df["contributor_zip"].tolist() == ["90210", "90210", "90210", "90210"]


def test_a_house_number_filed_alone_takes_the_donor_s_one_street_at_that_number():
    from fec.cleaning.addresses.donor_addresses import align_donor_addresses

    df = pd.DataFrame(
        {
            "donor_key": ["k", "k", "m", "m", "m"],
            "contributor_street_1": ["2655", "2655 E LAKE OF THE ISLES PKWY", "70", "70 FIVE TREES", "70 OAK ST"],
            "contributor_street_2": None,
            "contributor_city": "MINNEAPOLIS",
            "contributor_state": "MN",
            "contributor_zip": "55408",
        }
    )
    align_donor_addresses(df)
    # Donor m files two streets at 70: the number stays as filed.
    assert df["contributor_street_1"].tolist()[:3] == [
        "2655 E LAKE OF THE ISLES PKWY",
        "2655 E LAKE OF THE ISLES PKWY",
        "70",
    ]


def test_the_parser_keeps_every_part_of_a_filed_street():
    from fec.cleaning.addresses.standard_form import standard_street

    # Filed by KROUSE, RODGER (12 filings): a floor in Florida is a floor, not the state again.
    floor = standard_street("5200 TOWN CENTER CIR", "FL 4", "BOCA RATON", "FL", "33486")
    assert floor == ("5200 TOWN CENTER CIR", "FL 4")
    assert standard_street("1 MAIN ST", "FL 334", "BOCA RATON", "FL", "33486")[1] == ""  # the state and its ZIP
    # A word filed twice is two words; only a street type typed twice is written once (320 W 31 ST STREET).
    assert standard_street("8 8 MILE RD", "", "DETROIT", "MI", "48203")[0] == "8 8 MILE RD"
    assert standard_street("13900 BORA BORA WAY", "", "MARINA DEL REY", "CA", "90292")[0] == "13900 BORA BORA WAY"
    assert standard_street("320 W 31 ST STREET", "", "LOS ANGELES", "CA", "90007")[0] == "320 W 31 ST"
    # A direction ending the street stays, though the city starts with it; set off by a comma it is the city.
    assert standard_street("55 CENTRAL PARK WEST", "", "WEST NEW YORK", "NJ", "07093")[0] == "55 CENTRAL PARK W"
    assert standard_street("3208 BLOOMFIELD SHORE DRIVE, WEST", "", "WEST BLOOMFIELD", "MI", "48323")[0] == (
        "3208 BLOOMFIELD SHORE DR"
    )
    assert standard_street("490 HOLIDAY DRIVE, HALLANDALE BEAC", "", "HALLANDALE BEACH", "FL", "33009")[0] == (
        "490 HOLIDAY DR"
    )


def test_a_second_line_that_repeats_the_place_or_names_the_recipient_is_no_unit():
    from fec.cleaning.addresses.standard_form import standard_street

    # Filed by CANTOR, MARK and KANTER, FRED: a word of the city, a USPS city of the ZIP, cut by the field.
    assert standard_street("12283 OLIVE BLVD", "LOUI MO", "SAINT LOUIS", "MO", "63141")[1] == ""
    assert standard_street("10693 WEIL RD", "CINC OH", "MONTGOMERY", "OH", "45249")[1] == ""
    assert standard_street("5125 SUFFOLK DR", "FL BOCARA", "BOCA RATON", "FL", "33496")[1] == ""
    # C/O names who receives the mail, on the second line as on the first.
    assert standard_street("1111 SUMMER ST, STE 301", "C/O CACACE TUSCH & SANTAGATA", "STAMFORD", "CT", "06905") == (
        "1111 SUMMER ST",
        "STE 301",
    )
    # A line read as nothing else stays as filed.
    assert standard_street("3100 S OCEAN BLVD", "PH 603S", "PALM BEACH", "FL", "33480")[1] == "PH 603S"


def test_a_placeholder_is_cleared_from_both_street_lines():
    from fec.cleaning.addresses.standard_form import clear_non_street

    df = pd.DataFrame(
        {
            "contributor_street_1": ["HOME", "84 BIGELOW RD"],
            "contributor_street_2": ["APT 2", "NONE"],
            "contributor_first_name": ["A", "MARK"],
            "contributor_last_name": ["B", "RUBIN"],
        }
    )
    clear_non_street(df)
    assert df["contributor_street_1"].tolist()[1] == "84 BIGELOW RD"
    assert pd.isna(df.loc[0, "contributor_street_1"]) and pd.isna(df.loc[1, "contributor_street_2"])
    assert df.loc[0, "contributor_street_2"] == "APT 2"


def test_a_city_written_in_full_is_a_city_of_its_zip():
    from fec.cleaning.addresses.standard_form import city_is_in_zip, settle_state_and_zip

    # USPS lists MOUNTAIN BRK for 35213; standard_city writes MOUNTAIN BROOK.
    assert city_is_in_zip("MOUNTAIN BROOK", "35213")
    assert not city_is_in_zip("HOMEWOOD", "35213")
    df = pd.DataFrame(
        {"contributor_city": ["MOUNTAIN BROOK"], "contributor_state": ["GA"], "contributor_zip": ["35213"]}
    )
    settle_state_and_zip(df)
    assert df.loc[0, "contributor_state"] == "AL" and df.loc[0, "contributor_zip"] == "35213"


def _address_rules(tmp_path, rows):
    """Read fix rows, each written match_street,match_state,match_zip,street,unit,city,state,zip,source,match_unit,
    match_sub_id.
    """
    from fec.cleaning.addresses import address_rules
    from fec.rules import read_rule_rows

    header = "action,match_street,match_state,match_zip,street,unit,city,state,zip,source,match_unit,match_sub_id,"
    header += "other_street,other_zip,anchor_sub_id\n"
    lines = "".join(f"fix,{row},,,\n" for row in rows)
    (tmp_path / "address_rules.csv").write_text(header + lines, encoding="utf-8")
    return address_rules.build_address_fixes(read_rule_rows("address_rules.csv", tmp_path))


def test_address_rules_read_the_filings_as_they_were_before_any_rule(tmp_path):
    import pytest

    from fec.cleaning.addresses.address_rules import apply_address_rules

    df = pd.DataFrame(
        {
            "sub_id": ["1", "2"],
            "contributor_street_1": ["12230 HOLLOW RD", "12230 HOLLOW RD"],
            "contributor_street_2": [None, None],
            "contributor_city": ["KAMAS", "KAMAS"],
            "contributor_state": ["UT", "UT"],
            "contributor_zip": ["84036", "84036"],
        }
    )
    # The second rule was written against the first one's result: it reads the filed street, so it names nothing.
    chain = ["12230 HOLLOW RD,UT,84036,12230 BONE RD,,,,,a,,", "12230 BONE RD,UT,84036,12230 BONE HOLLOW RD,,,,,b,,"]
    for rows in (chain, chain[::-1]):
        filings = df.copy()
        apply_address_rules(filings, _address_rules(tmp_path, rows))
        assert filings["contributor_street_1"].tolist() == ["12230 BONE RD", "12230 BONE RD"]
    # A rule with a sub_id names that filing alone, whatever its street reads.
    filings = df.copy()
    apply_address_rules(filings, _address_rules(tmp_path, ["OTHER ST,UT,84036,12230 BONE HOLLOW RD,,,,,c,,2"]))
    assert filings["contributor_street_1"].tolist() == ["12230 HOLLOW RD", "12230 BONE HOLLOW RD"]
    # Two rules that write one cell of one filing stop the run.
    both = ["12230 HOLLOW RD,UT,84036,12230 BONE RD,,,,,a,,", "12230 HOLLOW RD,UT,84036,12230 X RD,,,,,b,,1"]
    with pytest.raises(ValueError, match="row 3"):
        apply_address_rules(df.copy(), _address_rules(tmp_path, both))
