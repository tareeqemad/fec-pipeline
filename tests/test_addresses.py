"""Tests of address cleaning and the reviewed address rules."""

from pathlib import Path

import pandas as pd
import pytest

from fec import geocode, paths, rules
from fec.clean import addresses

HOUSE_FILINGS = Path(__file__).parent / "fixtures" / "house_filings.csv"


def test_address_rule_can_clear_the_street(tmp_path):

    reviewed_rules = _address_rules(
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

    addresses.apply_address_rules(df, reviewed_rules)
    assert df["contributor_street_1"].isna().tolist() == [True, False]
    assert df["contributor_city"].tolist() == ["GARDENA", "BAY HARBOR ISLANDS"]


SAINT_LOUIS = ("SAINT LOUIS", "MO", "63141")


@pytest.mark.parametrize(
    ("filed", "standard"),
    [
        (("50 EAST 79TH STREET, 16D", "", *SAINT_LOUIS), ("50 E 79TH ST", "# 16D")),
        (("123 TOWN SQUARE PLACE #515", "", *SAINT_LOUIS), ("123 TOWN SQUARE PL", "# 515")),
        (("750 SOUTH ST", "", *SAINT_LOUIS), ("750 SOUTH ST", "")),
        (("374 N COAST HIGHWAY 101 SUITE 2", "", *SAINT_LOUIS), ("374 N COAST HWY 101", "STE 2")),
        (("9 W 57 ST", "PMB #333", *SAINT_LOUIS), ("9 W 57TH ST", "PMB 333")),
        (("181 BEACH 137TH STREET", "", *SAINT_LOUIS), ("181 BEACH 137TH ST", "")),
        (("4910 E MISSION HILL DR", "", *SAINT_LOUIS), ("4910 E MISSION HILL DR", "")),
        (("122 LA PLATA", "", *SAINT_LOUIS), ("122 LA PLATA", "")),
        (("1811 AVENUE V", "", *SAINT_LOUIS), ("1811 AVE V", "")),
        (("1811 AVE V", "", *SAINT_LOUIS), ("1811 AVE V", "")),
        (("123 MAIN ST", "5TH FLOOR", *SAINT_LOUIS), ("123 MAIN ST", "FL 5")),
        (("P.O. BOX 68033", "", *SAINT_LOUIS), ("PO BOX 68033", "")),
        (("C/O RED CURVE SOLUTIONS LLC", "138 CONANT ST STE 401", *SAINT_LOUIS), ("138 CONANT ST", "STE 401")),
        (("SOMEONE@GMAIL.COM", "", *SAINT_LOUIS), ("", "")),
        (("1 MAIN ST", "# 539", *SAINT_LOUIS), ("1 MAIN ST", "# 539")),
        (("1 MAIN ST", "SAIN MO", *SAINT_LOUIS), ("1 MAIN ST", "")),
        (("22649 SHAKER BLVD SAINT LOUIS MO 631", "", *SAINT_LOUIS), ("22649 SHAKER BLVD", "")),
        (("UNIT 8606 7485 VICTORY LANE", "", *SAINT_LOUIS), ("7485 VICTORY LN", "UNIT 8606")),
        (("13764RIVOLI DRIVE", "", *SAINT_LOUIS), ("13764 RIVOLI DR", "")),
        (("BOX 137", "", *SAINT_LOUIS), ("PO BOX 137", "")),
        (("12283 OLIVE BLVD", "LOUI MO", *SAINT_LOUIS), ("12283 OLIVE BLVD", "")),
        (("2655", "", "MINNEAPOLIS", "MN", "55408"), ("2655", "")),
        (("5200 TOWN CENTER CIR", "FL 4", "BOCA RATON", "FL", "33486"), ("5200 TOWN CENTER CIR", "FL 4")),
        (("1 MAIN ST", "FL 334", "BOCA RATON", "FL", "33486"), ("1 MAIN ST", "")),
        (("8 8 MILE RD", "", "DETROIT", "MI", "48203"), ("8 8 MILE RD", "")),
        (("13900 BORA BORA WAY", "", "MARINA DEL REY", "CA", "90292"), ("13900 BORA BORA WAY", "")),
        (("320 W 31 ST STREET", "", "LOS ANGELES", "CA", "90007"), ("320 W 31 ST", "")),
        (("55 CENTRAL PARK WEST", "", "WEST NEW YORK", "NJ", "07093"), ("55 CENTRAL PARK W", "")),
        (("3208 BLOOMFIELD SHORE DRIVE, WEST", "", "WEST BLOOMFIELD", "MI", "48323"), ("3208 BLOOMFIELD SHORE DR", "")),
        (("490 HOLIDAY DRIVE, HALLANDALE BEAC", "", "HALLANDALE BEACH", "FL", "33009"), ("490 HOLIDAY DR", "")),
        (("10693 WEIL RD", "CINC OH", "MONTGOMERY", "OH", "45249"), ("10693 WEIL RD", "")),
        (("5125 SUFFOLK DR", "FL BOCARA", "BOCA RATON", "FL", "33496"), ("5125 SUFFOLK DR", "")),
        (
            ("1111 SUMMER ST, STE 301", "C/O CACACE TUSCH & SANTAGATA", "STAMFORD", "CT", "06905"),
            ("1111 SUMMER ST", "STE 301"),
        ),
        (("3100 S OCEAN BLVD", "PH 603S", "PALM BEACH", "FL", "33480"), ("3100 S OCEAN BLVD", "PH 603S")),
    ],
)
def test_a_street_takes_the_usps_standard_form_and_keeps_every_filed_part(filed, standard):
    assert addresses.standardize_street(*filed) == standard


@pytest.mark.parametrize(
    ("filed", "standard"),
    [
        ("ST LOUIS", "SAINT LOUIS"),
        ("ST LOUS", "SAINT LOUIS"),
        ("CREVE COEUR", "CREVE COEUR"),
        ("SPRINGFIELD", "SPRINGFIELD"),
    ],
)
def test_a_city_takes_the_usps_name_of_its_zip(filed, standard):
    assert addresses.standardize_address("1 MAIN ST", "", filed, "MO", "63141")[2] == standard


def test_standardizing_the_filings_twice_changes_nothing():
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
    addresses.standardize_addresses(df)
    assert df.loc[0, ["contributor_street_1", "contributor_street_2"]].tolist() == ["123 E 13TH ST", "APT 4"]
    once = df.copy()
    addresses.standardize_addresses(df)
    pd.testing.assert_frame_equal(df, once)


def _house_filings():
    """Read the house filings fixture with numeric map points."""
    df = pd.read_csv(HOUSE_FILINGS, dtype=str, keep_default_na=False).set_index("sub_id", drop=False)
    for column in ("latitude", "longitude"):
        df[column] = pd.to_numeric(df[column])
    return df


def test_two_spellings_of_one_street_read_the_same():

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
        assert addresses.get_street_reading(first) == addresses.get_street_reading(second), (first, second)
    apart = [
        ("111 E MERRILL ST", "111 W MERRILL ST"),
        ("21 LADUE ESTATES DR", "21 W LADUE ESTATES DR"),
        ("595 WICKLOW RD", "595 WICKLOW CT"),
        ("2373 BROADWAY", "2373 BRODWAY"),
        ("250 W 81ST ST", "250 W 81"),
        ("35 E 67TH ST", "35 E 68TH ST"),
        ("200 E 83RD ST", "2008 E 3RD ST"),
        ("150 E 23RD ST", "1502 E 3RD ST"),
        ("533 48TH AVE", "5 33 48TH AVE"),
        ("25 HANOVER RD", "25A HANOVER RD"),
    ]
    for first, second in apart:
        assert addresses.get_street_reading(first) != addresses.get_street_reading(second), (first, second)
    assert addresses.get_street_reading("19539 TULSA ST", with_type=False) == addresses.get_street_reading(
        "19539 TULSA"
    )
    assert addresses.get_street_reading("4435 LA PORTALADA DR", with_type=False) == addresses.get_street_reading(
        "4435 LA PORTALADA"
    )


def test_one_donor_house_takes_one_spelling_and_nothing_else_moves():

    df = _house_filings()
    filed = df["contributor_street_1"].copy()
    addresses.align_donor_addresses(df, df["donor_key"])
    street = df["contributor_street_1"]

    assert street[["1", "2", "3"]].eq("6620 24TH ST N").all()
    assert street[["4", "5", "6"]].eq("230 W 78TH ST").all()
    assert street[["7", "8", "9"]].eq("7904 SEVEN MILE LN").all()
    unchanged = ["10", "11", "12", "13", "14", "15", "16", "17", "18", "19"]
    assert street[unchanged].eq(filed[unchanged]).all()


def _address_review(df, tmp_path, monkeypatch, left_as_filed=(), held_keys=frozenset()):
    """Write the address review and return its two_streets rows."""
    monkeypatch.setattr(paths, "ADDRESS_REVIEW_REPORT", tmp_path / "address_review.csv")
    geocode.write_address_review(df, {}, left_as_filed, held_keys)
    review = pd.read_csv(tmp_path / "address_review.csv", dtype=str, keep_default_na=False)
    return review[review["reason"].eq("two_streets")]


def test_a_house_under_two_streets_is_listed_with_the_distance_of_its_points(tmp_path, monkeypatch):
    found = _address_review(_house_filings(), tmp_path, monkeypatch).set_index("donor_keys")

    assert set(found.index) == {"a1", "b2", "c3", "d4", "e5"}
    merrill = found.loc["d4"]
    assert list(merrill[["street", "filings", "other_street", "other_filings"]]) == [
        "111 E MERRILL ST",
        "2",
        "111 W MERRILL ST",
        "1",
    ]
    assert 0.04 < float(merrill["km_apart"]) < 0.06
    assert found.loc["e5", "km_apart"] == ""
    held = _address_review(_house_filings(), tmp_path, monkeypatch, held_keys={"d4"})
    assert set(held["donor_keys"]) == {"a1", "b2", "c3", "e5"}


def test_one_donor_keeps_the_city_filed_at_each_street_of_one_zip():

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
    addresses.align_donor_addresses(df, df["donor_key"])
    assert df["contributor_city"].tolist() == ["HIDDEN HILLS", "HIDDEN HILLS", "CALABASAS", "HIDDEN HILLS"]


def test_one_house_takes_the_city_usps_gives_its_zip_and_a_street_filed_without_its_type_takes_it():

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
    addresses.align_donor_addresses(df, df["donor_key"])
    assert df["contributor_city"].tolist()[:3] == ["OLYMPIA"] * 3
    assert df["contributor_street_1"].tolist()[3:] == ["103 STANTON AVE"] * 3


def test_a_foreign_address_keeps_street_and_city_and_takes_zz_and_no_zip():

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
    cleaned = addresses.clean_addresses(filed.copy(), addresses.build_address_fixes([]), frozenset({"1"}))
    assert list(cleaned["contributor_street_1"]) == [
        "CALLE DOCTOR FOURQUET 33",
        "27 VERIDIAN CORPORATE CENTER",
        "1 MAIN ST",
    ]
    assert list(cleaned["contributor_city"]) == ["MADRID", "NASSAU BAHAMAS", "ANNISTON"]
    assert list(cleaned["contributor_state"]) == ["ZZ", "ZZ", "AL"]
    assert cleaned["contributor_zip"].isna().tolist() == [True, True, False]


def test_a_filing_with_no_state_or_a_state_abroad_reads_its_zip5():

    filed = pd.DataFrame(
        {
            "sub_id": ["1", "2"],
            "contributor_name": ["DOE, JANE", "DOE, JOHN"],
            "contributor_first_name": ["JANE", "JOHN"],
            "contributor_last_name": ["DOE", "DOE"],
            "entity_type": ["INDIVIDUAL"] * 2,
            "contributor_street_1": ["1 Main Street", "2 Main Street"],
            "contributor_street_2": [None, None],
            "contributor_city": ["NEW YORK", "ROCKVILLE"],
            "contributor_state": [None, "AE"],
            "contributor_zip": ["100241008", "208503769"],
        }
    )
    cleaned = addresses.clean_addresses(filed.copy(), addresses.build_address_fixes([]), frozenset())
    assert cleaned["contributor_zip"].tolist() == ["10024", "20850"]
    assert cleaned["contributor_state"].fillna("").tolist() == ["", "MD"]


def test_a_house_pair_read_and_left_as_filed_leaves_the_report(tmp_path, monkeypatch):
    df = pd.DataFrame(
        {
            "sub_id": ["1", "2", "3", "4"],
            "donor_key": ["k", "k", "m", "m"],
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
    assert list(found[["state", "sub_id", "other_sub_id"]].iloc[0]) == ["IL", "4", "3"]


def test_a_house_number_filed_alone_stays_the_house_and_has_no_map_point():

    assert addresses.get_house_number("2655") == "2655"
    assert not geocode.can_have_point("2655|MINNEAPOLIS|MN|55408")


def _left_as_filed(anchor_sub_id, street, zip_code, other_street, other_zip):
    """Return a left_as_filed row for a house pair."""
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
    addresses.align_donor_addresses(df, df["donor_key"])
    assert df["contributor_zip"].tolist() == ["90210", "90210", "90210", "90210"]


def test_a_house_number_filed_alone_takes_the_donor_s_one_street_at_that_number():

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
    addresses.align_donor_addresses(df, df["donor_key"])
    assert df["contributor_street_1"].tolist()[:3] == [
        "2655 E LAKE OF THE ISLES PKWY",
        "2655 E LAKE OF THE ISLES PKWY",
        "70",
    ]


def test_a_placeholder_is_cleared_from_both_street_lines():

    df = pd.DataFrame(
        {
            "contributor_street_1": ["HOME", "84 BIGELOW RD"],
            "contributor_street_2": ["APT 2", "NONE"],
            "contributor_first_name": ["A", "MARK"],
            "contributor_last_name": ["B", "RUBIN"],
        }
    )
    addresses.clear_non_street(df)
    assert df["contributor_street_1"].tolist()[1] == "84 BIGELOW RD"
    assert pd.isna(df.loc[0, "contributor_street_1"]) and pd.isna(df.loc[1, "contributor_street_2"])
    assert df.loc[0, "contributor_street_2"] == "APT 2"


def test_a_city_written_in_full_is_a_city_of_its_zip():

    assert addresses.is_city_in_zip("MOUNTAIN BROOK", "35213")
    assert not addresses.is_city_in_zip("HOMEWOOD", "35213")
    assert addresses.standardize_address("1 MAIN ST", "", "MOUNTAIN BROOK", "GA", "35213")[3:] == ("AL", "35213")
    assert addresses.standardize_address("1 MAIN ST", "", "ATLANTA", "GA", "35213")[3:] == ("GA", "")


def _address_rules(tmp_path, rows):
    """Read address fix rows given as text lines."""

    header = "action,match_street,match_state,match_zip,street,unit,city,state,zip,source,match_unit,match_sub_id,"
    header += "other_street,other_zip,anchor_sub_id\n"
    lines = "".join(f"fix,{row},,,\n" for row in rows)
    (tmp_path / "address_rules.csv").write_text(header + lines, encoding="utf-8")
    return addresses.build_address_fixes(rules.read_rule_rows("address_rules.csv", tmp_path))


def test_address_rules_read_the_filings_as_they_were_before_any_rule(tmp_path):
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
    chain = ["12230 HOLLOW RD,UT,84036,12230 BONE RD,,,,,a,,", "12230 BONE RD,UT,84036,12230 BONE HOLLOW RD,,,,,b,,"]
    for rows in (chain, chain[::-1]):
        filings = df.copy()
        addresses.apply_address_rules(filings, _address_rules(tmp_path, rows))
        assert filings["contributor_street_1"].tolist() == ["12230 BONE RD", "12230 BONE RD"]
    filings = df.copy()
    addresses.apply_address_rules(
        filings, _address_rules(tmp_path, ["OTHER ST,UT,84036,12230 BONE HOLLOW RD,,,,,c,,2"])
    )
    assert filings["contributor_street_1"].tolist() == ["12230 HOLLOW RD", "12230 BONE HOLLOW RD"]
    both = ["12230 HOLLOW RD,UT,84036,12230 BONE RD,,,,,a,,", "12230 HOLLOW RD,UT,84036,12230 X RD,,,,,b,,1"]
    with pytest.raises(ValueError, match=r"address_rules\.csv line 3 writes"):
        addresses.apply_address_rules(df.copy(), _address_rules(tmp_path, both))


def test_an_office_abroad_keeps_its_postal_code_and_a_us_office_its_zip5():

    assert addresses.standardize_office_address("1 ST CLAIR AVE W", "TORONTO", "ON", "M4T 1Y5")[3:] == ("ON", "M4T 1Y5")
    assert addresses.standardize_office_address("1 MAIN ST", "ROCKVILLE", "MD", "208503769")[3:] == ("MD", "20850")
