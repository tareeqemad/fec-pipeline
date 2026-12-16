"""Tests of names, entity types, work fields and corrections."""

import csv
import io

import pandas as pd
import pytest

from fec.clean import pipeline as cleaning_pipeline
from fec.clean.work import apply_donor_company_rows
from fec.common import CLEAN_COLUMNS
from fec.rules import RULE_FILES
from tests.rule_rows import company_names, filing_corrections, name_rules, no_rules, rule_rows, work


def test_failed_quality_gates_keep_the_previous_cleaned_file(tmp_path, monkeypatch):
    output = tmp_path / "contributions_cleaned.csv"
    output.write_text("previous good file\n", encoding="utf-8")
    cleaned = pd.DataFrame(
        {column: [""] for column in CLEAN_COLUMNS}
        | {
            "sub_id": ["1"],
            "recipient_committee": [None],
            "contributor_zip": ["60601"],
            "contributor_city": ["CHICAGO"],
            "contributor_state": ["IL"],
            "contributor_street_1": ["1 MAIN ST"],
            "contributor_street_2": [""],
        }
    )
    monkeypatch.setattr(cleaning_pipeline, "CLEANED_CSV", output)
    monkeypatch.setattr(cleaning_pipeline, "read_pipeline_csv", lambda path: cleaned.copy())
    monkeypatch.setattr(cleaning_pipeline, "QUALITY_GATES_JSON", tmp_path / "quality_gates.json")
    monkeypatch.setattr(cleaning_pipeline, "read_rules", no_rules)
    monkeypatch.setattr(cleaning_pipeline, "clean", lambda df, rules, keys: (df, df, []))
    monkeypatch.setattr(
        cleaning_pipeline,
        "run_quality_gates",
        lambda df, named: {"passed": False, "checks": {}, "issues": ["1 rows with a missing amount"]},
    )

    with pytest.raises(SystemExit):
        cleaning_pipeline.main()

    assert output.read_text(encoding="utf-8") == "previous good file\n"
    assert (tmp_path / "quality_gates.json").exists()


def test_reviewed_company_names_rewrite_short_and_misspelt_employers():
    from fec.clean.work import read_box

    reviewed = work(
        ("SPGI", "S&P GLOBAL"),
        ("C21 STORES", "CENTURY 21 STORES"),
        ("ABINITIO SOFTWARE", "AB INITIO SOFTWARE"),
    )
    filed = ["SPGI", "NMRK", "JPMC", "C21 STORES", "ABINITIO SOFTWARE", "SOFTERWARE"]
    assert [read_box(text, True, reviewed).company for text in filed] == [
        "S&P GLOBAL",
        "NMRK",
        "JPMC",
        "CENTURY 21 STORES",
        "AB INITIO SOFTWARE",
        "SOFTERWARE",
    ]


def test_employer_names_write_and_for_ampersand():
    from fec.clean.work import reviewed_employer_name

    reviewed = company_names(
        ("SPGI", "S&P GLOBAL"),
        ("GREENBERG TRAURIG PA", "GREENBERG TRAURIG", "spelling"),
        ("GOLDMAN SACHS & CO", "GOLDMAN SACHS", "spelling"),
    )
    assert reviewed_employer_name("ZORVAL & TARQUIN", reviewed) == "ZORVAL AND TARQUIN"
    assert reviewed_employer_name("Latham & Watkins", reviewed) == "LATHAM AND WATKINS"
    assert reviewed_employer_name("AT&T", reviewed) == "AT AND T"
    assert reviewed_employer_name("SPGI", reviewed) == "S&P GLOBAL"
    assert reviewed_employer_name("GREENBERG TRAURIG, P.A.", reviewed) == "GREENBERG TRAURIG"
    assert reviewed_employer_name("GOLDMAN, SACHS & CO", reviewed) == "GOLDMAN SACHS"


def test_word_lists_are_well_formed():
    import csv

    from fec.common import WORDS_CSV

    with open(WORDS_CSV, encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    assert rows[0] == ["list", "word", "means", "note"]
    assert all(len(row) == 4 for row in rows)
    listed = [(name, word, means) for name, word, means, _note in rows[1:]]
    assert len(listed) == len(set(listed)), "a word is written twice in one list"


def test_a_mistyped_list_name_is_an_error_not_an_empty_list():
    from fec.common import ordered_words, words

    assert "RETIRED" in words("status_words")
    with pytest.raises(KeyError, match="no list named retierd_words"):
        ordered_words("retierd_words")


def test_each_legal_form_is_written_once_with_its_source():
    from fec.common import LEGAL_FORMS, LEGAL_FORMS_NEVER_WORDS, LEGAL_SUFFIX_RE, word_rows

    rows = word_rows("legal_forms")
    assert {row["word"] for row in rows} == set(LEGAL_FORMS)
    assert all(row["note"] for row in rows), "a legal form without its source"
    assert {"LLC", "INC"} <= LEGAL_FORMS_NEVER_WORDS
    assert not {"CO", "PA"} & LEGAL_FORMS_NEVER_WORDS
    assert LEGAL_SUFFIX_RE.sub("", "ACME, L.L.C.") == "ACME"
    assert LEGAL_SUFFIX_RE.sub("", "ACME PAC, INC.") == "ACME PAC"
    assert LEGAL_SUFFIX_RE.sub("", "CHAMBER OF CO") == "CHAMBER OF CO"
    assert LEGAL_SUFFIX_RE.sub("", "A.L.P.") == "A.L.P."


def test_spellings_apart_only_by_the_or_a_legal_form_share_a_key():
    from fec.clean.work import company_spelling_key

    assert company_spelling_key("The Viterbi Group, LLC") == company_spelling_key("VITERBI GROUP") == "VITERBI GROUP"
    assert company_spelling_key("ADVOCATE BROKERAGE CORP") == company_spelling_key("ADVOCATE BROKERAGE INC.")
    assert company_spelling_key("LLC") == "LLC"
    assert company_spelling_key("VITERBI GROUP") != company_spelling_key("VITERBI CAPITAL GROUP")
    assert company_spelling_key("HOTELS UNLIMITED") == "HOTELS UNLIMITED"
    assert company_spelling_key("CITY AND COUNTY OF SAN FRANCISCO") == "CITY AND COUNTY OF SAN FRANCISCO"


def test_entity_type_from_committee_signal_and_company_evidence():
    from fec.clean.names import is_committee_name, read_names

    names = [
        "BANK, ELLYN",
        "KAHAN TRUST, DAVID",
        "BRITT FOR ALABAMA INC, KATIE MS.",
        "SUNPAC, SUNPAC",
        "AMALGAMATED BANK",
        "KRAFT GROUP LLC",
        "CLEVELAND BUILDING AND CONSTRUCTION TRADES COUNCIL",
        "SMITH, JOHN",
        "KLAIMAN OFFICE, ALLAN",
        "BELLFORMISSOURI, WESLEY MR",
    ]
    df = pd.DataFrame(
        {
            "sub_id": [str(i) for i in range(len(names))],
            "contributor_name": names,
            "contributor_first_name": [
                "ELLYN",
                "DAVID",
                "KATIE",
                "",
                "",
                "",
                "",
                "JOHN",
                "ALLAN",
                "WESLEY",
            ],
            "contributor_last_name": [
                "BANK",
                "KAHAN TRUST",
                "BRITT FOR ALABAMA INC",
                "",
                "",
                "",
                "",
                "SMITH",
                "KLAIMAN OFFICE",
                "BELLFORMISSOURI",
            ],
            "contributor_employer": [
                "ACME LLC",
                "",
                "",
                "",
                "",
                "",
                "",
                "ACME LLC",
                "UROLOGY CENTER",
                "",
            ],
            "contributor_occupation": [
                "ANALYST",
                "",
                "",
                "",
                "",
                "",
                "",
                "ANALYST",
                "MEDICAL DOCTOR",
                "",
            ],
            "occupation_category": [None] * len(names),
            "is_individual": [False, False, False, True, False, True, False, False, True, True],
        }
    )
    df["fec_entity_type"] = None

    read_names(df, name_rules(), company_names())

    assert df["entity_type"].tolist() == [
        "INDIVIDUAL",
        "ORGANIZATION",
        "COMMITTEE/PAC",
        "COMMITTEE/PAC",
        "ORGANIZATION",
        "ORGANIZATION",
        "ORGANIZATION",
        "INDIVIDUAL",
        "INDIVIDUAL",
        "COMMITTEE/PAC",
    ]
    assert is_committee_name("TEAM HAGERTY, BILL SEN.") and is_committee_name("DON DAVIS FOR NC, DON")
    assert not is_committee_name("BANK OF AMERICA") and not is_committee_name("SMITH, JOHN")


def test_an_occupation_with_no_row_has_no_category():
    from fec.clean.work import read_filing_work

    rules = work(categories={"ATTORNEY": "LEGAL", "RETIRED": "RETIRED"})
    assert read_filing_work("", "ATTORNEY", ("", ""), rules)[1:3] == ("ATTORNEY", "LEGAL")
    assert read_filing_work("", "PEDIATRIC CARDIAC SURGEON", ("", ""), rules)[1:3] == ("PEDIATRIC CARDIAC SURGEON", "")
    assert read_filing_work("", "", ("", ""), rules)[1:3] == ("", "NO OCCUPATION")
    assert read_filing_work("RETIRED", "", ("", ""), rules)[1:] == ("", "RETIRED", "RETIRED")


def test_occupations_csv_reads_a_text_once_and_gives_one_job_one_category():
    from tests.rule_rows import occupations

    read = occupations(*WORK_OCCUPATION_ROWS)
    assert read.readings["ATTY"] == "ATTORNEY" and read.readings["PRIVATE"] == ""
    assert read.statuses["SSELF"] == "SELF-EMPLOYED" and read.statuses["RETIRED TEACHER"] == "RETIRED"
    with pytest.raises(ValueError, match="read again"):
        occupations({"text": "ATTY", "occupation": "ATTORNEY"}, {"text": "ATTORNEY", "occupation": "ATTORNEY AT LAW"})
    with pytest.raises(ValueError, match="two categories"):
        occupations(
            {"text": "ATTY", "occupation": "ATTORNEY", "category": "OTHER"}, {"text": "ATTORNEY", "category": "LEGAL"}
        )


def test_status_word_reads_a_slip_and_leaves_other_words():
    from fec.clean.work import read_box, status_word, tidy_box_text

    assert status_word("RETIERD") == "RETIRED"
    assert status_word("RETRIED") == "RETIRED"
    assert status_word("SE;F EMPLOYED") == "SELF-EMPLOYED"
    assert status_word("SELF-EMPLO") == "SELF-EMPLOYED"
    assert status_word("NOT EMOLOYED") == "NOT EMPLOYED"
    assert status_word("HOUSE WIFE") == "HOUSEWIFE"
    assert status_word("RETIRED") == "RETIRED"
    for word in (
        "PRESIDENT",
        "RESIDENT",
        "RETAILER",
        "HOMEOWNER",
        "STUDIO",
        "RET",
        "SELF",
        "RETIREMENT PLANNER",
    ):
        assert status_word(word) is None, word
    rules = _work()
    assert read_box(tidy_box_text("Self Employeed", True), True, rules).status == "SELF-EMPLOYED"
    assert read_box("ACME LLC", True, rules).company == "ACME LLC"
    assert read_box("UN EMPLOYED", False, rules).status == "NOT EMPLOYED"


WORK_CATEGORIES = {
    "ATTORNEY": "LEGAL",
    "LAW": "LEGAL",
    "MEDICAL": "MEDICAL / HEALTHCARE",
    "REAL ESTATE": "REAL ESTATE",
    "REAL ESTATE MANAGEMENT": "REAL ESTATE",
    "VENTURE CAPITALIST": "FINANCE / INVESTMENT",
    "VOLUNTEER": "NONPROFIT / PHILANTHROPY",
    "WEALTH MANAGEMENT": "FINANCE / INVESTMENT",
    "PARTNER": "MANAGEMENT",
    "ENGINEER": "TECHNOLOGY",
    "TEACHER": "EDUCATION",
    "INDEPENDENT CONTRACTOR": "SELF-EMPLOYED",
    "RETIRED": "RETIRED",
    "HOMEMAKER": "HOMEMAKER",
}
WORK_OCCUPATION_ROWS = (
    {"text": "SELF", "occupation": "SELF-EMPLOYED", "status": "SELF-EMPLOYED"},
    {"text": "SSELF", "occupation": "SELF-EMPLOYED", "status": "SELF-EMPLOYED"},
    {"text": "UNEMPLOYED", "occupation": "NOT EMPLOYED", "status": "NOT EMPLOYED"},
    {"text": "ATTY", "occupation": "ATTORNEY", "category": "LEGAL"},
    {"text": "DR", "occupation": "DOCTOR"},
    {"text": "PRIVATE", "occupation": "[CLEAR]"},
    {"text": "COMPANY", "occupation": "[CLEAR]"},
    {"text": "NOT PROVIDING", "occupation": "[CLEAR]"},
    {"text": "RETIRED TEACHER", "occupation": "TEACHER", "status": "RETIRED", "category": "EDUCATION"},
    {"text": "UCLA RETIRED", "occupation": "RETIRED", "status": "RETIRED", "category": "RETIRED"},
    {"text": "HOUSEWIFE", "occupation": "HOMEMAKER", "status": "HOMEMAKER", "category": "HOMEMAKER"},
)
WORK_COMPANY_ROWS = (
    ("WOLF, RIFKIN", "WOLF RIFKIN"),
    ("SKY MANAGEMENT CORPORATION", "SKY MANAGEMENT"),
    ("ACME CO", "ACME COMPANY", "spelling"),
    ("UCLA RETIRED", "UCLA"),
)


def _work():
    """Return the work rules the work tests read."""
    return work(*WORK_COMPANY_ROWS, categories=WORK_CATEGORIES, occupation_rows=WORK_OCCUPATION_ROWS)


def _read(rows):
    """Return each filing's company, status and occupation as read."""
    from fec.clean.work import read_work

    df = pd.DataFrame(rows, columns=["contributor_name", "contributor_employer", "contributor_occupation"])
    df["entity_type"] = "INDIVIDUAL"
    df["contributor_last_name"] = df["contributor_name"].str.split(", ").str[0]
    df["contributor_first_name"] = df["contributor_name"].str.split(", ").str[1]
    df["sub_id"] = [str(number) for number in range(len(df))]
    read_work(df, _work(), pd.Series(dtype=object))
    return list(zip(df["contributor_employer"].fillna(""), df["_work_status"], df["contributor_occupation"].fillna("")))


def test_wrong_results_the_audit_of_2026_11_29_found():
    cases = {
        ("A, B", "REAL ESTATE MANAGEMENT", "SKY MANAGEMENT CORPORATION"): (
            "SKY MANAGEMENT",
            "",
            "REAL ESTATE MANAGEMENT",
        ),
        ("A, B", "MEDICAL", "MEDICAL"): ("", "", "MEDICAL"),
        ("A, B", "REAL ESTATE", "REAL ESTATE"): ("", "", "REAL ESTATE"),
        ("A, B", "NOT PROVIDING", "NOT PROVIDING"): ("", "", ""),
        ("A, B", "NOT PROVIDING", "ENGINEER"): ("", "", "ENGINEER"),
        ("A, B", "ACME LLC", "PRIVATE"): ("ACME LLC", "", ""),
    }
    assert dict(zip(cases, _read(list(cases)), strict=True)) == cases


def test_a_company_one_letter_from_a_job_noun_is_still_an_employer():
    assert _read([("A, B", "GARTNER", "ANALYST"), ("A, B", "PARTNER", "")]) == [
        ("GARTNER", "", "ANALYST"),
        ("", "", "PARTNER"),
    ]


def test_a_field_is_kept_as_filed_not_written_out_as_a_job():
    from fec.clean.work import read_box

    assert _read([("A, B", "ACME LLC", "LAW"), ("A, B", "SELF", "MED")]) == [
        ("ACME LLC", "", "LAW"),
        ("", "SELF-EMPLOYED", "MED"),
    ]
    assert read_box("LAW", False, _work()).category == "LEGAL"
    assert read_box("MED", False, _work()).category == ""


def test_a_short_employer_is_named_only_by_a_rule_of_its_donor():
    reviewed = company_names(("TH", "TEAMHEALTH", "spelling", "4072420241978925735"))
    df = pd.DataFrame(
        {
            "sub_id": ["4072420241978925735", "1", "2"],
            "donor_key": ["cooper", "cooper", "someone else"],
            "entity_type": "INDIVIDUAL",
            "identity_status": "confirmed",
            "contributor_employer": [None, None, None],
            "_employer_text": ["TH", "TH", "TH"],
        }
    )
    apply_donor_company_rows(df, reviewed)
    assert df["contributor_employer"].fillna("").tolist() == ["TEAMHEALTH", "TEAMHEALTH", ""]
    assert _read([("A, B", "TH", "DR")]) == [("", "", "DOCTOR")]


def _employers_after_names(filings, reviewed=None):
    """Return employers after the donor company rows apply."""
    df = pd.DataFrame(filings, columns=["donor_key", "contributor_employer"])
    df = df.assign(
        sub_id=[str(number) for number in range(len(df))],
        entity_type="INDIVIDUAL",
        identity_status="confirmed",
        _employer_text="",
    )
    apply_donor_company_rows(df, reviewed or company_names())
    return df["contributor_employer"].tolist()


def test_donor_matching_compares_employers_by_whole_words():
    from fec.match.proof import normalize_employer

    assert normalize_employer("The Acme Co.") == normalize_employer("ACME CORP") == "ACME"
    assert normalize_employer("COHEN CONSULTING") == "COHEN CONSULTING"
    assert normalize_employer("FIRST INCOME FUND") == "FIRST INCOME FUND"


def _pairs_to_read(filings, reviewed=None):
    """Return one donor's employer name pairs left to read."""
    from fec.clean.work import own_spelling_pairs

    df = pd.DataFrame(filings, columns=["donor_key", "contributor_employer"])
    df = df.assign(
        sub_id=[str(number) for number in range(len(df))], entity_type="INDIVIDUAL", identity_status="confirmed"
    )
    found = own_spelling_pairs(df, reviewed or company_names())
    return [(name, other, apart) for _donor, name, other, apart in found]


def test_code_never_chooses_between_two_names_of_one_donor():
    filings = [("a", "ACUITY CAPITAL LLC")] * 3 + [("a", "ACUTIY CAPITAL LLC"), ("a", "ACUITY CAPITAL")]
    filings += [("b", "ARDEA")] * 5 + [("b", "ARDEA PARTNERS")]
    assert _employers_after_names(filings) == [name for _donor, name in filings]


def test_two_names_of_one_donor_that_may_be_one_company_are_listed_for_a_reviewed_row():
    filings = [("a", "ACUITY CAPITAL LLC")] * 3 + [("a", "ACUTIY CAPITAL LLC"), ("b", "ACUITY CAPITOL")]
    assert _pairs_to_read(filings) == [("ACUITY CAPITAL LLC", "ACUTIY CAPITAL LLC", "slip")]
    filings = [("a", "JASPER RIVER LLC")] * 2 + [("a", "JASPER RIVER"), ("b", "JASPER RIVER")]
    assert _pairs_to_read(filings) == [("JASPER RIVER", "JASPER RIVER LLC", "legal form")]
    filings = [("a", "THE ARDEA LLC")] * 2 + [("a", "ARDEA PARTNERS LP"), ("a", "ARDEAN")]
    assert _pairs_to_read(filings) == [("ARDEA PARTNERS LP", "THE ARDEA LLC", "shorter name")]
    filings = [("a", "STORE 12 OUTLET")] * 2 + [("a", "STORE 13 OUTLET")] + [("a", "TKB CO")] * 2 + [("a", "TK CO")]
    filings += [("b", "DELTA"), ("c", "DELTA GALIL")]
    assert _pairs_to_read(filings) == []


def test_a_pair_a_person_kept_apart_leaves_the_list():
    filings = [("a", "DELTA"), ("a", "DELTA GALIL")]
    assert _pairs_to_read(filings) == [("DELTA", "DELTA GALIL", "shorter name")]
    assert _pairs_to_read(filings, company_names(("DELTA", "DELTA GALIL", "apart"))) == []


def test_a_pair_kept_apart_for_one_donor_leaves_the_list_for_that_donor_only():
    filings = [("a", "WELLS FARGO"), ("a", "WELLS FARGO ADVISORS"), ("b", "WELLS FARGO"), ("b", "WELLS FARGO ADVISORS")]
    reviewed = company_names(("WELLS FARGO", "WELLS FARGO ADVISORS", "apart", "0"))
    assert _pairs_to_read(filings, reviewed) == [("WELLS FARGO", "WELLS FARGO ADVISORS", "shorter name")]


def test_rules_that_contradict_each_other_stop_the_run():
    with pytest.raises(ValueError, match="both join and keep apart"):
        company_names(("GOOGLE LLC", "GOOGLE", "spelling"), ("GOOGLE, LLC", "GOOGLE", "apart"))
    reviewed = company_names(("DELTA", "DELTA GALIL", "apart"), ("DELTA", "DELTA GALIL", "spelling", "0"))
    with pytest.raises(ValueError, match="joins names kept apart"):
        _employers_after_names([("a", "DELTA")], reviewed)
    reviewed = company_names(("YS YECH", "YS TECH", "spelling", "0"), ("YS TECH", "YS TECH USA", "spelling", "0"))
    with pytest.raises(ValueError, match="leads to another row"):
        _employers_after_names([("a", "YS YECH"), ("a", "YS TECH")], reviewed)


def test_an_apart_row_joins_nothing():
    from fec.clean.work import reviewed_employer_name

    reviewed = company_names(("COMPASS", "COMPASS INC", "apart"))
    assert frozenset(("COMPASS", "COMPASS INC")) in reviewed.apart_for_everyone
    assert reviewed_employer_name("Compass, Inc.", reviewed) == "COMPASS INC"
    assert reviewed_employer_name("COMPASS", reviewed) == "COMPASS"


def test_the_status_is_read_from_either_box_and_the_box_keeps_a_company_only():
    from fec.clean.work import resolve_employers

    df = pd.DataFrame(
        {
            "sub_id": ["1", "2", "3", "4", "5", "6"],
            "donor_key": ["a", "b", "c", "d", "e", "f"],
            "identity_status": "confirmed",
            "entity_type": "INDIVIDUAL",
            "contributor_employer": [None, "ACME LLC", "JAMS", None, "ACME LLC", "BETA LLC"],
            "_work_status": ["SELF-EMPLOYED", "NOT EMPLOYED", "RETIRED", "", "", "SELF-EMPLOYED"],
            "contribution_receipt_date": "2026-01-01",
        }
    )
    resolve_employers(df, (), _work())
    assert df["employer_status"].tolist() == [
        "self_employed",
        "not_employed",
        "retired",
        "missing",
        "active",
        "self_employed",
    ]
    assert df["contributor_employer"].fillna("").tolist() == ["", "", "", "", "ACME LLC", "BETA LLC"]
    assert df["previous_employer"].tolist() == ["", "", "JAMS", "", "", ""]


def test_work_fields_are_read_from_the_filed_pair():
    cases = {
        ("A, B", "SELF", "ATTORNEY"): ("", "SELF-EMPLOYED", "ATTORNEY"),
        ("A, B", "ACME LLC", "ATTY"): ("ACME LLC", "", "ATTORNEY"),
        ("A, B", "ACME LLC", "XXX"): ("ACME LLC", "", "XXX"),
        ("A, B", "", "RETIRED TEACHER"): ("", "RETIRED", "TEACHER"),
        ("A, B", "UCLA RETIRED", "PROFESSOR"): ("UCLA", "RETIRED", "PROFESSOR"),
        ("A, B", "HOUSEWIFE", ""): ("", "NOT EMPLOYED", ""),
        ("A, B", "NONE", "HOMEMAKER"): ("", "NOT EMPLOYED", "HOMEMAKER"),
        ("A, B", "SELF EMPLOYEED", ""): ("", "SELF-EMPLOYED", ""),
        ("A, B", "ACME LLC", "INDEPENDENT CONTRACTOR"): ("ACME LLC", "SELF-EMPLOYED", "INDEPENDENT CONTRACTOR"),
        ("A, B", "SELF", "RETIRED"): ("", "RETIRED", "RETIRED"),
        ("A, B", "HOUSEWIFE", "RETIRED"): ("", "RETIRED", "RETIRED"),
        ("A, B", "VOLUNTEER", "VOLUNTEER"): ("", "", "VOLUNTEER"),
        ("A, B", "43209876", "LIBRARIAN"): ("", "", "LIBRARIAN"),
        ("A, B", "A@B.COM", "ENGINEER"): ("", "", "ENGINEER"),
        ("A, B", "NM", "ENGINEER"): ("", "", "ENGINEER"),
        ("A, B", "ATTORNEY", "WOLF, RIFKIN"): ("WOLF RIFKIN", "", "ATTORNEY"),
        ("A, B", "ATTORNEY", ""): ("", "", "ATTORNEY"),
        ("A, B", "ATTORNEY", "RETIRED"): ("", "RETIRED", "ATTORNEY"),
        ("A, B", "CONSULTANT", "INVESTOR"): ("CONSULTANT", "", "INVESTOR"),
        ("A, B", "ATTORNEY", "ATTORNEY"): ("", "", "ATTORNEY"),
        ("A, B", "", "ACME CO"): ("", "", "ACME CO"),
        ("A, B", "ACME CO", ""): ("ACME COMPANY", "", ""),
        ("A, B", "SELF-EMPLOYED", "COMPANY"): ("", "SELF-EMPLOYED", ""),
        ("DOE, JANE", "JANE DOE", "WRITER"): ("", "SELF-EMPLOYED", "WRITER"),
        ("DOE, JANE", "JANE DOE LLC", "WRITER"): ("JANE DOE LLC", "", "WRITER"),
    }
    assert dict(zip(cases, _read(list(cases)), strict=True)) == cases


def test_a_box_without_a_row_is_a_company_or_a_job_unless_it_names_nothing():
    from fec.clean.work import read_box

    rules = work(("GE", "GE"))
    values = ["43209876", "A@B.COM", "NM", "GE", "ACME LLC"]
    assert [read_box(value, True, rules).company for value in values] == ["", "", "", "GE", "ACME LLC"]
    assert [read_box(value, False, rules).job for value in values] == ["", "", "", "", "ACME LLC"]


def test_a_name_is_read_once_from_its_three_boxes():
    from fec.clean.names import read_name

    assert read_name("GALICI, SR., DR. VINCENT", "DR. VINCENT", "GALICI, SR.") == (
        "GALICI, VINCENT",
        "VINCENT",
        "GALICI",
    )
    assert read_name("POLLOCK MD, TODD", "TODD", "POLLOCK MD") == (
        "POLLOCK, TODD",
        "TODD",
        "POLLOCK",
    )
    assert read_name("GERENRAICH, DPM, KENNY", "KENNY", "GERENRAICH, DPM") == (
        "GERENRAICH, KENNY",
        "KENNY",
        "GERENRAICH",
    )
    assert read_name("YOUNGMAN, CARL M.", "CARL M.", "YOUNGMAN") == (
        "YOUNGMAN, CARL M",
        "CARL M",
        "YOUNGMAN",
    )
    assert read_name("BERGER, J.R.", "J.R.", "BERGER") == ("BERGER, J R", "J R", "BERGER")
    assert read_name("OSHER, LOREN MARK", "LOREN", "OSHER") == (
        "OSHER, LOREN MARK",
        "LOREN MARK",
        "OSHER",
    )
    assert read_name("ELLIOTT FELSON, ELLIOTT FELSON", "ELLIOTT FELSON", "ELLIOTT FELSON") == (
        "FELSON, ELLIOTT",
        "ELLIOTT",
        "FELSON",
    )
    assert read_name("MOND, MRS", "MRS", "MOND") == (
        "MOND, MRS",
        "",
        "MOND",
    )
    assert read_name("DE TOLEDO, PHILIP", "PHILIP", "DE TOLEDO") == (
        "DE TOLEDO, PHILIP",
        "PHILIP",
        "DE TOLEDO",
    )
    assert read_name("CHALME'', RAYMOND", "RAYMOND", "CHALME''") == (
        "CHALME', RAYMOND",
        "RAYMOND",
        "CHALME'",
    )


def test_reviewed_filing_cells_replace_or_clear():
    from fec.rules import apply_filing_corrections

    rows = filing_corrections(
        {"sub_id": "10", "contributor_employer": "Smith & Jones, LLC", "source": "test"},
        {"sub_id": "11", "contributor_employer": "[CLEAR]", "source": "test"},
        dict.fromkeys(RULE_FILES["filing_corrections.csv"][0].split(), "OTHER") | {"sub_id": "13"},
    )
    df = pd.DataFrame({"sub_id": ["10", "11", "1"], "contributor_employer": "FILED", "contributor_occupation": "JOB"})
    apply_filing_corrections(df, rows)
    assert df["contributor_employer"].fillna("").tolist() == ["Smith & Jones, LLC", "", "FILED"]
    assert df["contributor_occupation"].tolist() == ["JOB"] * 3


def test_a_corrected_occupation_takes_its_own_category_unless_the_row_gives_one():
    from fec.clean.work import read_work
    from fec.rules import apply_filing_corrections, reviewed_categories

    rows = filing_corrections(
        {"sub_id": "1", "contributor_occupation": "ATTY", "contributor_employer": "ACME LLC"},
        {"sub_id": "2", "contributor_occupation": "ATTY", "occupation_category": "OTHER"},
    )
    df = pd.DataFrame(
        {"sub_id": ["1", "2", "3"], "contributor_occupation": "FILER", "contributor_employer": "ACME LLC"}
    )
    df = df.assign(entity_type="INDIVIDUAL", contributor_first_name="", contributor_last_name="")
    apply_filing_corrections(df, rows)
    read_work(df, _work(), reviewed_categories(rows))
    assert df["contributor_occupation"].tolist() == ["ATTORNEY", "ATTORNEY", "FILER"]
    assert df["occupation_category"].tolist() == ["LEGAL", "OTHER", ""]


def _previous_employers_of(filings, tmp_path, reviewed_rows="", row_order=None):
    """Run previous_employers on these filings."""
    from fec.clean import work as previous_employer

    written = csv.DictReader(io.StringIO("sub_id,name,previous_employer,source,note\n" + reviewed_rows))
    df = pd.DataFrame(
        {
            "sub_id": [str(1000 + number) for number in range(len(filings))],
            "donor_key": [filing[0] for filing in filings],
            "contribution_receipt_date": [filing[1] for filing in filings],
            "contributor_employer": [filing[3] for filing in filings],
            "previous_employer": [filing[4] for filing in filings],
            "entity_type": ["INDIVIDUAL"] * len(filings),
            "identity_status": [filing[5] for filing in filings],
        }
    )
    status = pd.Series([filing[2] for filing in filings])
    df["contributor_employer"] = df["contributor_employer"].where(status.isin(["active", "self_employed"]), "")
    df.loc[status.eq("retired"), "contributor_employer"] = df.loc[status.eq("retired"), "previous_employer"]
    if row_order is not None:
        df, status = df.loc[row_order], status.loc[row_order]
    reviewed = tuple(rule_rows("filing_corrections.csv", *written))
    return previous_employer.previous_employers(df, status, reviewed, work())


def test_previous_employer_comes_from_an_earlier_filing_never_a_later_one(tmp_path):
    filings = [
        ("epstein", "2024-02-10", "active", "MAGIC", "", "confirmed"),
        ("epstein", "2024-05-21", "retired", "RETIRED", "", "confirmed"),
        ("epstein", "2025-09-28", "not_employed", "NOT EMPLOYED", "", "confirmed"),
        ("epstein", "2025-10-01", "retired", "RETIRED", "", "confirmed"),
        ("adler", "2022-03-21", "retired", "RETIRED", "", "confirmed"),
        ("adler", "2023-06-01", "active", "ACME", "", "confirmed"),
        ("adler", "2025-01-10", "retired", "RETIRED", "", "confirmed"),
    ]
    found = _previous_employers_of(filings, tmp_path)
    assert found[1] == "MAGIC"
    assert found[3] == "MAGIC"
    assert found[4] == ""
    assert found[6] == "ACME"
    assert (found[[0, 2, 5]] == "").all()


def test_a_retired_filing_keeps_the_company_it_names_when_the_donor_works_later(tmp_path):
    filings = [
        ("shamah", "2023-05-22", "active", "OLD FIRM", "", "confirmed"),
        ("shamah", "2024-02-13", "retired", "RETIRED", "FIT FOR LIFE", "confirmed"),
        ("shamah", "2024-03-08", "retired", "RETIRED", "", "confirmed"),
        ("shamah", "2024-10-22", "active", "NEW FIRM", "", "confirmed"),
    ]
    found = _previous_employers_of(filings, tmp_path)
    assert found[1] == "FIT FOR LIFE"
    assert found[2] == "FIT FOR LIFE"


def test_a_reviewed_previous_employer_wins_on_every_retired_filing(tmp_path):
    filings = [
        ("storch", "2022-06-23", "retired", "RETIRED", "", "confirmed"),
        ("storch", "2022-09-16", "active", "ARISE", "", "confirmed"),
        ("storch", "2024-03-05", "retired", "RETIRED", "NAMED HERE", "confirmed"),
        ("cleared", "2022-01-01", "active", "TIGER", "", "confirmed"),
        ("cleared", "2023-01-01", "retired", "RETIRED", "", "confirmed"),
    ]
    rows = "1002,STORCH,ARISE CAPITAL PARTNERS,test,\n1004,CLEARED,[CLEAR],test,\n"
    found = _previous_employers_of(filings, tmp_path, rows)
    assert found[0] == "ARISE CAPITAL PARTNERS"
    assert found[2] == "ARISE CAPITAL PARTNERS"
    assert found[4] == ""


def test_a_held_donor_keeps_only_what_its_own_filing_names(tmp_path):
    filings = [
        ("meyers", "2022-01-01", "active", "ACME", "", "held"),
        ("meyers", "2023-01-01", "retired", "RETIRED", "", "held"),
        ("meyers", "2024-01-01", "retired", "RETIRED", "OWN FIRM", "held"),
    ]
    found = _previous_employers_of(filings, tmp_path)
    assert found[1] == ""
    assert found[2] == "OWN FIRM"


def test_two_filings_on_one_day_give_the_same_answer_in_any_row_order(tmp_path):
    filings = [
        ("calmas", "2026-08-08", "active", "NPS RENT ASSURANCE", "", "confirmed"),
        ("calmas", "2026-09-08", "active", "OTHER FIRM", "", "confirmed"),
        ("calmas", "2026-09-08", "retired", "RETIRED", "", "confirmed"),
    ]
    found = _previous_employers_of(filings, tmp_path)
    reordered = _previous_employers_of(filings, tmp_path, row_order=[2, 1, 0])
    assert found[2] == "OTHER FIRM"
    assert reordered[2] == "OTHER FIRM"


def test_reading_a_cleaned_name_again_changes_nothing():
    from fec.clean.names import read_name
    from tests.fixtures.build_golden import SAMPLE_RAW

    filed = pd.read_csv(SAMPLE_RAW, dtype=str, keep_default_na=False)
    columns = ["contributor_name", "contributor_first_name", "contributor_last_name"]
    names = set(zip(*(filed[column].str.upper() for column in columns), strict=True))
    assert len(names) > 1000
    for name in names:
        once = read_name(*name)
        assert read_name(*once) == once, name
        assert "." not in "".join(once), name


def test_initials_and_a_second_name_after_a_separator_are_listed_as_their_own_kind():
    filings = [("a", "BMA")] * 2 + [("a", "BRAMAN MANAGEMENT ASSOCIATION")] * 3
    assert _pairs_to_read(filings) == [("BMA", "BRAMAN MANAGEMENT ASSOCIATION", "initials")]
    filings = [("a", "SUMMIT HEALTH")] * 2 + [("a", "SUMMIT HEALTH / VILLAGEMD")]
    assert _pairs_to_read(filings) == [("SUMMIT HEALTH", "SUMMIT HEALTH / VILLAGEMD", "second name after a separator")]
    filings = [("a", "EDDIES")] * 2 + [("a", "EDDIE'S OF ROLAND PARK")]
    assert _pairs_to_read(filings) == [("EDDIE'S OF ROLAND PARK", "EDDIES", "shorter name")]


def test_a_company_word_written_short_is_its_own_kind_and_a_word_may_mean_two():
    assert _pairs_to_read([("a", "ROBICO MGMT"), ("a", "ROBICO MANAGEMENT")]) == [
        ("ROBICO MANAGEMENT", "ROBICO MGMT", "short word")
    ]
    assert _pairs_to_read([("a", "BERMAN ENT"), ("a", "BERMAN ENTERPRISES")])[0][2] == "short word"
    assert _pairs_to_read([("a", "ABRAMS ENT"), ("a", "ABRAMS ENTERTAINMENT")])[0][2] == "short word"
    assert _pairs_to_read([("a", "ATLANTIC ENT"), ("a", "ATLANTIC ENERGY")]) == []


def test_a_missing_value_is_written_in_no_other_list():
    from fec.common import WORDS_CSV, read_rows

    rows = read_rows(WORDS_CSV)
    missing = {row["word"] for row in rows if row["list"] == "missing_values"}
    elsewhere = {(row["list"], row["word"]) for row in rows if row["list"] != "missing_values"}
    assert not {(name, word) for name, word in elsewhere if word in missing}


def test_iv_ends_a_surname_only_after_a_comma():
    from fec.clean.names import read_name

    assert read_name("SMITH, JOHN", "JOHN", "SMITH, IV") == ("SMITH, JOHN", "JOHN", "SMITH")
    assert read_name("SMITH IV, JOHN", "JOHN", "SMITH IV") == ("SMITH IV, JOHN", "JOHN", "SMITH IV")


def test_a_reviewed_name_row_gives_the_name_and_the_type():
    from fec.clean.names import read_names

    rules = name_rules(
        {
            "action": "name_fix",
            "name_a": "BANK, FIRST CENTRAL",
            "canonical_name": "FIRST CENTRAL SAVINGS BANK",
            "entity_type": "ORGANIZATION",
        },
        {"action": "name_fix", "name_a": "SCHIFF FOR CONGRESS", "canonical_name": "SCHIFF FOR SENATE"},
        {"action": "name_fix", "sub_id": "3", "canonical_name": "GAFFEN, YEHUDI"},
        {"action": "entity_type", "name_a": "HDS HERCULES", "entity_type": "ORGANIZATION"},
    )
    df = pd.DataFrame(
        {
            "sub_id": ["1", "2", "3", "4"],
            "contributor_name": ["BANK, FIRST CENTRAL", "SCHIFF FOR CONGRESS", "GAFFEN, YEHDUI", "HDS HERCULES"],
            "contributor_first_name": ["FIRST CENTRAL", None, "YEHDUI", None],
            "contributor_last_name": ["BANK", None, "GAFFEN", None],
            "contributor_employer": ["SELF", None, "ACME", None],
            "contributor_occupation": ["BANKER", None, "CEO", None],
            "fec_entity_type": ["IND", "PAC", "IND", "PAC"],
            "is_individual": [True, False, True, False],
        }
    )
    read_names(df, rules, company_names())
    assert df["contributor_name"].tolist() == [
        "FIRST CENTRAL SAVINGS BANK",
        "SCHIFF FOR SENATE",
        "GAFFEN, YEHUDI",
        "HDS HERCULES",
    ]
    assert df["entity_type"].tolist() == ["ORGANIZATION", "COMMITTEE/PAC", "INDIVIDUAL", "ORGANIZATION"]
    assert pd.isna(df.at[0, "contributor_employer"]) and df.at[2, "contributor_employer"] == "ACME"
    assert df.at[2, "contributor_first_name"] == "YEHUDI"


def test_a_name_row_cannot_give_a_person_type():
    with pytest.raises(ValueError, match="line 2 has the unknown entity_type 'INDIVIDUAL'"):
        name_rules({"action": "name_fix", "name_a": "A", "canonical_name": "B", "entity_type": "INDIVIDUAL"})
