"""Hard rules of cleaning, and of shared code it uses."""

import pandas as pd
import pytest

from fec.cleaning import addresses, companies, work
from fec.shared import files, gates, rules
from tests import filings, rule_rows


# Return one name filed in two cities of one state.
def _two_cities():
    return [
        filings.row("601", "QUILLBERG, ROCHELLE", "ENCINO", "CA", "91316", "1 ELM ST", ""),
        filings.row("602", "QUILLBERG, ROCHELLE", "WOODLAND HILLS", "CA", "91436", "2 OAK ST", ""),
    ]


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


def test_a_filing_with_no_name_stops_at_a_gate():
    nameless = filings.row("2", "DOE, JO", "CITY", "NY", "10001", "1 ELM ST") | {"contributor_last_name": ""}
    df = pd.DataFrame([filings.row("1", "DOE, JO", "CITY", "NY", "10001", "1 ELM ST"), nameless])
    df["previous_employer"], df["donor_key"] = "", ["a", "b"]
    assert gates.run_quality_gates(df) == ["every filing has a last name: 1 filing(s) do not, the first 2"]


# A row written V.P. is never matched: refused.
def test_an_occupation_row_no_tidied_box_reaches_stops_the_run():
    row = {"text": "V.P.", "occupation": "VICE PRESIDENT", "status": "", "category": "", "source": "test"}
    rows = rule_rows.rule_rows("occupations.csv", row)
    with pytest.raises(ValueError, match="no filed box keeps"):
        work.build_occupations(rows)


# A Canadian postal code gives no US ZIP.
def test_a_zip_with_letters_is_no_zip_and_no_proof():
    assert addresses.get_five_digit_zip("M5V 3L9") == ""


def test_a_direction_glued_to_a_street_number_is_split():
    street = addresses.standardize_office_address("201 W70TH ST", "NEW YORK", "NY", "10023")[0]
    assert street == "201 W 70TH ST"


def test_a_title_beside_the_filers_name_reads_the_same_with_or_without_periods():
    boxes = ["JO DOE", "JO DOE M.D.", "JO DOE MD", "JO DOE, P.A."]
    df = pd.DataFrame(
        [filings.row(str(n), "DOE, JO", "CITY", "NY", "10001", "1 ELM ST", box) for n, box in enumerate(boxes)]
    )
    df["contributor_occupation"] = "SALES & MARKETING"
    occupations = work.build_occupations(rule_rows.rule_rows("occupations.csv"))
    work_rules = work.WorkRules(companies.build_company_names([]), occupations)
    work.read_work(df, work_rules, pd.Series(dtype=str))
    assert df["_company"].eq("").tolist() == [True, False, False, False]
    assert df["_company"][1] == df["_company"][2]
    assert df["contributor_occupation"].eq("SALES AND MARKETING").all()


def test_two_rules_of_one_donor_that_differ_stop_the_run_and_never_overwrite():
    donor_of = {"1": "a", "2": "a", "3": "b"}
    same = rules.map_rules_to_donors([("1", "ACME"), ("2", "ACME"), ("3", "ZINC")], donor_of, "test")
    assert same == {"a": "ACME", "b": "ZINC"}
    with pytest.raises(ValueError, match="'ACME', and 'ZINC' at filing 2"):
        rules.map_rules_to_donors([("1", "ACME"), ("2", "ZINC")], donor_of, "test")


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
    files.write_json_atomic(path, {"a": 1})
    with pytest.raises(TypeError):
        files.write_json_atomic(path, {"a": object()})
    assert path.read_text(encoding="utf-8") == '{"a": 1}'
    assert [each.name for each in tmp_path.iterdir()] == ["file.json"]
