"""Tests of address cleaning: the USPS form and the reviewed address rules."""

from pathlib import Path

import pandas as pd

HOUSE_FILINGS = Path(__file__).parent / "fixtures" / "house_filings.csv"


def test_address_rule_can_clear_the_street(tmp_path):
    from fec.cleaning.addresses import address_rules

    rules_csv = tmp_path / "address_rules.csv"
    rules_csv.write_text(
        "match_street,match_state,match_zip,street,unit,city,state,zip,source,match_unit,match_sub_id\n"
        "CALIFORNIA SUPPLY,CA,90247,[CLEAR],,,,,the street field held a company name,,\n"
        "1150 KANE CONCOURSE,FL,33154,1150 KANE CONCOURSE,,BAY HARBOR ISLANDS,,,county records,,\n",
        encoding="utf-8",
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

    address_rules.apply_address_rules(df, address_rules.read_address_rules(rules_csv))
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
            "sub_id": ["1", "2"],
            "contributor_street_1": ["123 East 13th Street Apt 4", "10 Downing St"],
            "contributor_street_2": ["", ""],
            "contributor_city": ["Anniston", "London"],
            "contributor_state": ["AL", "ZZ"],
            "contributor_zip": ["362011234", "SW1A 2AA"],
        }
    )
    standardize_addresses(df, frozenset())
    assert df.loc[0, ["contributor_street_1", "contributor_street_2"]].tolist() == [
        "123 E 13TH ST",
        "APT 4",
    ]
    assert df.loc[1, "contributor_street_1"] == "10 Downing St"  # foreign: as filed
    once = df.copy()
    standardize_addresses(df, frozenset())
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
        ("7904 SEVEN MILE LN", "7904 7 MILE LANE"),
        ("1148 FIFTH AVE", "1148 5TH AVE"),
        ("27 SAINT JAMES DR", "27 ST JAMES DRIVE"),
        ("3626 TIMBERSIDE CIRCLE DR", "3626 TIMBERSIDE CIR DR"),
        ("478 SOUTH PKWY", "478 SOUTH PARKWAY"),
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
    ]
    for first, second in apart:
        assert street_reading(first) != street_reading(second), (first, second)


def test_one_donor_house_takes_one_spelling_and_nothing_else_moves():
    from fec.cleaning.addresses.donor_addresses import align_houses

    df = _house_filings()
    filed = df["contributor_street_1"].copy()
    align_houses(df)
    street = df["contributor_street_1"]

    assert street[["1", "2", "3"]].eq("6620 24TH ST N").all()
    assert street[["4", "5", "6"]].eq("230 W 78TH ST").all()  # a glued letter never wins, though filed more
    assert street[["7", "8", "9"]].eq("7904 SEVEN MILE LN").all()
    # Two streets, another donor, another ZIP and a held filing keep what was filed.
    unchanged = ["10", "11", "12", "13", "14", "15", "16", "17", "18", "19"]
    assert street[unchanged].eq(filed[unchanged]).all()


def test_a_house_under_two_streets_is_listed_with_its_evidence():
    from fec.geocoding.house_spellings import find_house_spellings

    found = find_house_spellings(_house_filings(), {}, pd.Series(dtype=str), frozenset(), ()).set_index("donor_key")

    # Before align_houses, the house of a1 is listed too; after it only the two-street houses would remain.
    assert set(found.index) == {"a1", "b2", "c3", "d4", "e5"}
    merrill = found.loc["d4"]
    assert (merrill["street_a"], merrill["filings_a"], merrill["street_b"], merrill["filings_b"]) == (
        "111 E MERRILL ST",
        2,
        "111 W MERRILL ST",
        1,
    )
    assert merrill["first_b"] == "2025-02-05" and not merrill["same_month"]
    assert 0.04 < merrill["km_apart"] < 0.06
    broadway = found.loc["e5"]
    assert broadway["same_month"] and broadway["km_apart"] == ""  # BRODWAY has no map point


def test_one_donor_keeps_the_city_filed_at_each_street_of_one_zip():
    from fec.cleaning.addresses.donor_addresses import align_place

    # Hidden Hills and Calabasas share ZIP 91302: the city filed at a street stays with that street.
    df = pd.DataFrame(
        {
            "entity_type": ["INDIVIDUAL"] * 4,
            "contributor_name": ["ROE, JANE", "ROE, JANE", "ROE, JANE", "DOE, JOHN"],
            "contributor_street_1": ["1 SPUR LN", "1 SPUR LN", "2 PARK SORRENTO", "3 BRIDLE PATH"],
            "contributor_city": ["HIDDEN HILLS", "HIDDEN HILLS", "CALABASAS", "HIDDEN HILLS"],
            "contributor_state": ["CA"] * 4,
            "contributor_zip": ["91302"] * 4,
        }
    )
    align_place(df)
    assert df["contributor_city"].tolist() == ["HIDDEN HILLS", "HIDDEN HILLS", "CALABASAS", "HIDDEN HILLS"]


def test_a_foreign_address_keeps_street_and_city_and_takes_zz_and_no_zip():
    from fec.cleaning.addresses.foreign_addresses import restore_foreign_addresses, snapshot_foreign_addresses

    filed = pd.DataFrame(
        {
            "sub_id": ["1", "2"],
            "contributor_street_1": ["CALLE DOCTOR FOURQUET 33", "27 VERIDIAN CORPORATE CENTER"],
            "contributor_street_2": [None, None],
            "contributor_city": ["MADRID", "NASSAU BAHAMAS"],
            "contributor_state": ["IL", "ZZ"],
            "contributor_zip": ["28012", "00000"],
        }
    )
    snapshot = snapshot_foreign_addresses(filed, frozenset())
    cleaned = filed.copy()
    cleaned["contributor_street_1"] = ["CALLE DOCTOR FOURQUET", "27 VERIDIAN CORPORATE CTR"]
    restore_foreign_addresses(cleaned, snapshot)
    assert list(cleaned["contributor_street_1"]) == list(filed["contributor_street_1"])
    assert list(cleaned["contributor_city"]) == ["MADRID", "NASSAU BAHAMAS"]
    assert list(cleaned["contributor_state"]) == ["ZZ", "ZZ"]
    assert cleaned["contributor_zip"].isna().all()


def test_a_house_pair_read_and_left_as_filed_leaves_the_report():
    from fec.geocoding import house_spellings

    df = pd.DataFrame(
        {
            "sub_id": ["1", "2", "3", "4"],
            "donor_key": ["k", "k", "m", "m"],
            "contributor_name": ["DOE, JOHN", "DOE, JOHN", "ROE, JANE", "ROE, JANE"],
            "entity_type": "INDIVIDUAL",
            "identity_status": "confirmed",
            "contributor_street_1": ["10 E MAIN ST", "10 W MAIN ST", "5 OAK RD", "5 OAK LN"],
            "contributor_street_2": None,
            "contributor_city": "SPRINGFIELD",
            "contributor_state": "IL",
            "contributor_zip": "62701",
            "contribution_receipt_date": ["2024-01-01", "2025-01-01", "2024-01-01", "2024-01-05"],
            "latitude": None,
            "longitude": None,
        }
    )
    read = (_left_as_filed("k", "10 E MAIN ST", "62701", "10 W MAIN ST", ""),)
    found = house_spellings.find_house_spellings(df, {}, pd.Series(dtype=str), frozenset(), read)
    assert list(found["donor_key"]) == ["m"]
    # The spelling filed most first; at a tie, in alphabetical order (5 OAK LN, then 5 OAK RD).
    assert list(found[["state", "sub_id_a", "sub_id_b"]].iloc[0]) == ["IL", "4", "3"]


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


def _left_as_filed(donor_key, street, zip_code, other_street, other_zip):
    """A row of addresses_left_as_filed.csv: a pair of one donor's house read and left as filed."""
    return {
        "street": street,
        "city": "",
        "state": "",
        "zip": zip_code,
        "other_street": other_street,
        "other_zip": other_zip,
        "donor_key": donor_key,
        "source": "test",
    }


def test_one_street_under_two_zips_is_listed_and_a_reviewed_row_takes_it_off():
    from fec.geocoding import house_spellings

    df = pd.DataFrame(
        {
            "sub_id": ["1", "2", "3"],
            "donor_key": "k",
            "contributor_name": "DOE, JOHN",
            "entity_type": "INDIVIDUAL",
            "identity_status": "confirmed",
            "contributor_street_1": "203 N MAPLE DR",
            "contributor_street_2": None,
            "contributor_city": "BEVERLY HILLS",
            "contributor_state": "CA",
            "contributor_zip": ["90210", "90210", "90310"],
            "contribution_receipt_date": ["2024-01-01", "2024-02-01", "2025-01-01"],
            "latitude": None,
            "longitude": None,
        }
    )
    plus4 = pd.Series({"1": "1234", "2": "1234", "3": ""})
    found = house_spellings.find_house_spellings(df, {}, plus4, frozenset(), ())
    assert list(found[["zip_a", "zip_b", "plus4_a", "plus4_b"]].iloc[0]) == ["90210", "90310", "1234", ""]
    read = (_left_as_filed("k", "203 N MAPLE DR", "90310", "203 N MAPLE DR", "90210"),)
    assert house_spellings.find_house_spellings(df, {}, plus4, frozenset(), read).empty


def test_a_zip_no_usps_list_gives_the_city_takes_the_house_s_own_zip():
    from fec.cleaning.addresses.donor_addresses import settle_zip_by_city

    df = pd.DataFrame(
        {
            "entity_type": "INDIVIDUAL",
            "contributor_name": "KHODARI, ALBERT",
            "contributor_street_1": "203 N MAPLE DR",
            "contributor_city": "BEVERLY HILLS",
            "contributor_state": "CA",
            "contributor_zip": ["90210", "90210", "90310"],
        }
    )
    settle_zip_by_city(df)
    assert df["contributor_zip"].tolist() == ["90210", "90210", "90210"]


def test_a_house_number_filed_alone_takes_the_donor_s_one_street_at_that_number():
    from fec.cleaning.addresses.donor_addresses import fill_number_only_streets

    df = pd.DataFrame(
        {
            "entity_type": "INDIVIDUAL",
            "identity_status": "confirmed",
            "donor_key": ["k", "k", "m", "m", "m"],
            "contributor_street_1": ["2655", "2655 E LAKE OF THE ISLES PKWY", "70", "70 FIVE TREES", "70 OAK ST"],
            "contributor_zip": "55408",
        }
    )
    fill_number_only_streets(df)
    # Donor m files two streets at 70: the number stays as filed.
    assert df["contributor_street_1"].tolist()[:3] == [
        "2655 E LAKE OF THE ISLES PKWY",
        "2655 E LAKE OF THE ISLES PKWY",
        "70",
    ]
