"""Tests of names, entity types, work fields and corrections."""

import csv
import io

import pandas as pd
import pytest

from fec import common, paths, rules
from fec.clean import names, pipeline, work
from fec.match import proof
from tests import rule_rows
from tests.fixtures import build_golden


def test_failed_quality_gates_keep_the_previous_cleaned_file(tmp_path, monkeypatch):
    output = tmp_path / "contributions_cleaned.csv"
    output.write_text("previous good file\n", encoding="utf-8")
    cleaned = pd.DataFrame(
        {column: [""] for column in common.CLEANED_COLUMNS}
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
    monkeypatch.setattr(paths, "CLEANED_FILINGS", output)
    monkeypatch.setattr(common, "read_pipeline_csv", lambda path: cleaned.copy())
    monkeypatch.setattr(paths, "QUALITY_GATES_REPORT", tmp_path / "quality_gates.json")
    monkeypatch.setattr(rules, "read_rules", rule_rows.no_rules)
    monkeypatch.setattr(pipeline, "clean", lambda df, reviewed_rules, keys: (df, []))
    monkeypatch.setattr(
        pipeline,
        "run_quality_gates",
        lambda df, named: {"passed": False, "checks": {}, "issues": ["1 rows with a missing amount"]},
    )

    with pytest.raises(SystemExit):
        pipeline.main()

    assert output.read_text(encoding="utf-8") == "previous good file\n"
    assert (tmp_path / "quality_gates.json").exists()


@pytest.mark.parametrize(
    ("filed", "reviewed"),
    [
        ("SPGI", "S&P GLOBAL"),
        ("NMRK", "NMRK"),
        ("C21 STORES", "CENTURY 21 STORES"),
        ("ABINITIO SOFTWARE", "AB INITIO SOFTWARE"),
        ("SOFTERWARE", "SOFTERWARE"),
        ("ZORVAL & TARQUIN", "ZORVAL AND TARQUIN"),
        ("Latham & Watkins", "LATHAM AND WATKINS"),
        ("AT&T", "AT AND T"),
        ("GREENBERG TRAURIG, P.A.", "GREENBERG TRAURIG"),
        ("GOLDMAN, SACHS & CO", "GOLDMAN SACHS"),
        ("Compass, Inc.", "COMPASS INC"),
        ("COMPASS", "COMPASS"),
    ],
)
def test_a_filed_employer_takes_its_reviewed_name_else_is_tidied(filed, reviewed):
    company_names = rule_rows.company_names(
        ("SPGI", "S&P GLOBAL"),
        ("C21 STORES", "CENTURY 21 STORES"),
        ("ABINITIO SOFTWARE", "AB INITIO SOFTWARE"),
        ("GREENBERG TRAURIG PA", "GREENBERG TRAURIG", "spelling"),
        ("GOLDMAN SACHS & CO", "GOLDMAN SACHS", "spelling"),
        ("COMPASS", "COMPASS INC", "apart"),
    )
    assert work.get_reviewed_employer_name(filed, company_names) == reviewed


def test_word_lists_are_well_formed():
    with open(paths.WORDS, encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    assert rows[0] == ["list", "word", "means", "note"]
    assert all(len(row) == 4 for row in rows)
    listed = [(name, word, means) for name, word, means, _note in rows[1:]]
    assert len(listed) == len(set(listed)), "a word is written twice in one list"


def test_a_mistyped_list_name_is_an_error_not_an_empty_list():

    assert "RETIRED" in common.get_words("status_words")
    with pytest.raises(KeyError, match="no list named retierd_words"):
        common.get_ordered_words("retierd_words")


def test_each_legal_form_is_written_once_with_its_source():

    rows = common.get_word_rows("legal_forms")
    assert {row["word"] for row in rows} == set(common.LEGAL_FORMS)
    assert all(row["note"] for row in rows), "a legal form without its source"
    assert common.LEGAL_SUFFIX_RE.sub("", "ACME, L.L.C.") == "ACME"
    assert common.LEGAL_SUFFIX_RE.sub("", "ACME PAC, INC.") == "ACME PAC"
    assert common.LEGAL_SUFFIX_RE.sub("", "CHAMBER OF CO") == "CHAMBER OF CO"
    assert common.LEGAL_SUFFIX_RE.sub("", "A.L.P.") == "A.L.P."


def test_spellings_apart_only_by_the_or_a_legal_form_share_a_key():

    assert (
        work.make_company_spelling_key("The Viterbi Group, LLC")
        == work.make_company_spelling_key("VITERBI GROUP")
        == "VITERBI GROUP"
    )
    assert work.make_company_spelling_key("ADVOCATE BROKERAGE CORP") == work.make_company_spelling_key(
        "ADVOCATE BROKERAGE INC."
    )
    assert work.make_company_spelling_key("LLC") == "LLC"
    assert work.make_company_spelling_key("VITERBI GROUP") != work.make_company_spelling_key("VITERBI CAPITAL GROUP")
    assert work.make_company_spelling_key("HOTELS UNLIMITED") == "HOTELS UNLIMITED"
    assert work.make_company_spelling_key("CITY AND COUNTY OF SAN FRANCISCO") == "CITY AND COUNTY OF SAN FRANCISCO"


@pytest.mark.parametrize(
    ("employer", "occupation", "read"),
    [
        ("", "ATTORNEY", ("ATTORNEY", "LEGAL", "")),
        ("", "LAW", ("LAW", "LEGAL", "")),
        ("", "MED", ("MED", "", "")),
        ("", "PEDIATRIC CARDIAC SURGEON", ("PEDIATRIC CARDIAC SURGEON", "", "")),
        ("", "", ("", "NO OCCUPATION", "")),
        ("RETIRED", "", ("", "RETIRED", "RETIRED")),
    ],
)
def test_an_occupation_has_the_category_of_its_row_else_none(employer, occupation, read):
    assert work.read_filing_work(employer, occupation, ("", ""), _work())[1:] == read


def test_occupations_csv_reads_a_text_once_and_gives_one_job_one_category():

    read = rule_rows.occupations(*WORK_OCCUPATION_ROWS)
    assert read.readings["ATTY"] == "ATTORNEY" and read.readings["PRIVATE"] == ""
    assert read.statuses["SSELF"] == "SELF-EMPLOYED" and read.statuses["RETIRED TEACHER"] == "RETIRED"
    with pytest.raises(ValueError, match="read again"):
        rule_rows.occupations(
            {"text": "ATTY", "occupation": "ATTORNEY"}, {"text": "ATTORNEY", "occupation": "ATTORNEY AT LAW"}
        )
    with pytest.raises(ValueError, match="two categories"):
        rule_rows.occupations(
            {"text": "ATTY", "occupation": "ATTORNEY", "category": "OTHER"}, {"text": "ATTORNEY", "category": "LEGAL"}
        )


def test_status_word_reads_a_slip_and_leaves_other_words():
    slips = {"RETIERD": "RETIRED", "RETRIED": "RETIRED", "SE;F EMPLOYED": "SELF-EMPLOYED"}
    slips |= {"SELF-EMPLO": "SELF-EMPLOYED", "NOT EMOLOYED": "NOT EMPLOYED", "HOUSE WIFE": "HOUSEWIFE"}
    assert {word: work.read_status_word(word) for word in [*slips, "RETIRED"]} == slips | {"RETIRED": "RETIRED"}
    for word in ("PRESIDENT", "RESIDENT", "RETAILER", "HOMEOWNER", "STUDIO", "RET", "SELF", "RETIREMENT PLANNER"):
        assert work.read_status_word(word) is None, word
    assert work.read_box(work.tidy_box_text("Self Employeed", True), True, _work()).status == "SELF-EMPLOYED"
    assert work.read_box("UN EMPLOYED", False, _work()).status == "NOT EMPLOYED"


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
    return rule_rows.work_rules(*WORK_COMPANY_ROWS, categories=WORK_CATEGORIES, occupation_rows=WORK_OCCUPATION_ROWS)


def _read(rows):
    """Return each filing's company, status and occupation as read."""

    df = pd.DataFrame(rows, columns=["contributor_name", "contributor_employer", "contributor_occupation"])
    df["entity_type"] = "INDIVIDUAL"
    df["contributor_last_name"] = df["contributor_name"].str.split(", ").str[0]
    df["contributor_first_name"] = df["contributor_name"].str.split(", ").str[1]
    df["sub_id"] = [str(number) for number in range(len(df))]
    work.read_work(df, _work(), pd.Series(dtype=object))
    return list(zip(df["_company"], df["_work_status"], df["contributor_occupation"].fillna("")))


def test_a_short_employer_is_named_only_by_a_rule_of_its_donor():
    reviewed = rule_rows.company_names(("TH", "TEAMHEALTH", "spelling", "4072420241978925735"))
    df = pd.DataFrame(
        {
            "sub_id": ["4072420241978925735", "1", "2"],
            "donor_key": ["cooper", "cooper", "someone else"],
            "entity_type": "INDIVIDUAL",
            "identity_status": "confirmed",
            "_company": "",
            "_employer_text": ["TH", "TH", "TH"],
            "_work_status": "",
            "contribution_receipt_date": "2026-01-01",
        }
    )
    work.resolve_employers(df, (), work.WorkRules(reviewed, _work().occupations))
    assert df["contributor_employer"].fillna("").tolist() == ["TEAMHEALTH", "TEAMHEALTH", ""]
    assert _read([("A, B", "TH", "DR")]) == [("", "", "DOCTOR")]


def _donor_employers(filings):
    """Return filings given as (donor key, employer) pairs."""
    df = pd.DataFrame(filings, columns=["donor_key", "contributor_employer"])
    numbers = [str(number) for number in range(len(df))]
    df = df.assign(sub_id=numbers, entity_type="INDIVIDUAL", identity_status="confirmed", _employer_text="")
    return df.assign(_company=df["contributor_employer"], _work_status="", contribution_receipt_date="2026-01-01")


def _employers_after_names(filings, reviewed=None):
    """Return employers after the donor company rows apply."""
    df = _donor_employers(filings)
    work.resolve_employers(df, (), work.WorkRules(reviewed or rule_rows.company_names(), _work().occupations))
    return df["contributor_employer"].tolist()


def test_donor_matching_compares_employers_by_whole_words():

    assert proof.normalize_employer("The Acme Co.") == proof.normalize_employer("ACME CORP") == "ACME"
    assert proof.normalize_employer("COHEN CONSULTING") == "COHEN CONSULTING"
    assert proof.normalize_employer("FIRST INCOME FUND") == "FIRST INCOME FUND"


def _pairs_to_read(filings, reviewed=None):
    """Return one donor's employer name pairs left to read."""
    found = work.find_own_spelling_pairs(_donor_employers(filings), reviewed or rule_rows.company_names())
    return [(name, other, apart) for _donor, name, other, apart in found]


def test_code_never_chooses_between_two_names_of_one_donor():
    filings = [("a", "ACUITY CAPITAL LLC")] * 3 + [("a", "ACUTIY CAPITAL LLC"), ("a", "ACUITY CAPITAL")]
    filings += [("b", "ARDEA")] * 5 + [("b", "ARDEA PARTNERS")]
    assert _employers_after_names(filings) == [name for _donor, name in filings]


@pytest.mark.parametrize(
    ("filings", "company_rows", "listed"),
    [
        (
            [("a", "ACUITY CAPITAL LLC")] * 3 + [("a", "ACUTIY CAPITAL LLC"), ("b", "ACUITY CAPITOL")],
            (),
            [("ACUITY CAPITAL LLC", "ACUTIY CAPITAL LLC", "slip")],
        ),
        (
            [("a", "JASPER RIVER LLC")] * 2 + [("a", "JASPER RIVER"), ("b", "JASPER RIVER")],
            (),
            [("JASPER RIVER", "JASPER RIVER LLC", "legal form")],
        ),
        (
            [("a", "THE ARDEA LLC")] * 2 + [("a", "ARDEA PARTNERS LP"), ("a", "ARDEAN")],
            (),
            [("ARDEA PARTNERS LP", "THE ARDEA LLC", "shorter name")],
        ),
        (
            [("a", "STORE 12 OUTLET")] * 2 + [("a", "STORE 13 OUTLET")] + [("a", "TKB CO")] * 2 + [("a", "TK CO")],
            (),
            [],
        ),
        ([("b", "DELTA"), ("c", "DELTA GALIL")], (), []),
        ([("a", "DELTA"), ("a", "DELTA GALIL")], (), [("DELTA", "DELTA GALIL", "shorter name")]),
        ([("a", "DELTA"), ("a", "DELTA GALIL")], (("DELTA", "DELTA GALIL", "apart"),), []),
        (
            [("a", "WELLS FARGO"), ("a", "WELLS FARGO ADVISORS"), ("b", "WELLS FARGO"), ("b", "WELLS FARGO ADVISORS")],
            (("WELLS FARGO", "WELLS FARGO ADVISORS", "apart", "0"),),
            [("WELLS FARGO", "WELLS FARGO ADVISORS", "shorter name")],
        ),
        (
            [("a", "BMA")] * 2 + [("a", "BRAMAN MANAGEMENT ASSOCIATION")] * 3,
            (),
            [("BMA", "BRAMAN MANAGEMENT ASSOCIATION", "initials")],
        ),
        (
            [("a", "SUMMIT HEALTH")] * 2 + [("a", "SUMMIT HEALTH / VILLAGEMD")],
            (),
            [("SUMMIT HEALTH", "SUMMIT HEALTH / VILLAGEMD", "second name after a separator")],
        ),
        (
            [("a", "EDDIES")] * 2 + [("a", "EDDIE'S OF ROLAND PARK")],
            (),
            [("EDDIE'S OF ROLAND PARK", "EDDIES", "shorter name")],
        ),
        ([("a", "ROBICO MGMT"), ("a", "ROBICO MANAGEMENT")], (), [("ROBICO MANAGEMENT", "ROBICO MGMT", "short word")]),
        ([("a", "BERMAN ENT"), ("a", "BERMAN ENTERPRISES")], (), [("BERMAN ENT", "BERMAN ENTERPRISES", "short word")]),
        (
            [("a", "ABRAMS ENT"), ("a", "ABRAMS ENTERTAINMENT")],
            (),
            [("ABRAMS ENT", "ABRAMS ENTERTAINMENT", "short word")],
        ),
        ([("a", "ATLANTIC ENT"), ("a", "ATLANTIC ENERGY")], (), []),
    ],
)
def test_two_names_of_one_donor_that_may_be_one_company_are_listed_by_kind(filings, company_rows, listed):
    assert _pairs_to_read(filings, rule_rows.company_names(*company_rows)) == listed


def test_rules_that_contradict_each_other_stop_the_run():
    with pytest.raises(ValueError, match="both join and keep apart"):
        rule_rows.company_names(("GOOGLE LLC", "GOOGLE", "spelling"), ("GOOGLE, LLC", "GOOGLE", "apart"))
    reviewed = rule_rows.company_names(("DELTA", "DELTA GALIL", "apart"), ("DELTA", "DELTA GALIL", "spelling", "0"))
    with pytest.raises(ValueError, match="joins names kept apart"):
        _employers_after_names([("a", "DELTA")], reviewed)
    reviewed = rule_rows.company_names(
        ("YS YECH", "YS TECH", "spelling", "0"), ("YS TECH", "YS TECH USA", "spelling", "0")
    )
    with pytest.raises(ValueError, match="leads to another row"):
        _employers_after_names([("a", "YS YECH"), ("a", "YS TECH")], reviewed)


def test_the_status_is_read_from_either_box_and_the_box_keeps_a_company_only():

    df = pd.DataFrame(
        {
            "sub_id": ["1", "2", "3", "4", "5", "6"],
            "donor_key": ["a", "b", "c", "d", "e", "f"],
            "identity_status": "confirmed",
            "entity_type": "INDIVIDUAL",
            "_company": ["", "ACME LLC", "JAMS", "", "ACME LLC", "BETA LLC"],
            "_employer_text": "",
            "_work_status": ["SELF-EMPLOYED", "NOT EMPLOYED", "RETIRED", "", "", "SELF-EMPLOYED"],
            "contribution_receipt_date": "2026-01-01",
        }
    )
    work.resolve_employers(df, (), _work())
    assert df["employer_status"].fillna("").tolist() == [
        "self_employed",
        "not_employed",
        "retired",
        "",
        "",
        "self_employed",
    ]
    assert df["contributor_employer"].fillna("").tolist() == ["", "", "", "", "ACME LLC", "BETA LLC"]
    assert df["previous_employer"].tolist() == ["", "", "JAMS", "", "", ""]


def test_work_fields_are_read_from_the_filed_pair():
    cases = {
        ("A, B", "SELF", "ATTORNEY"): ("", "SELF-EMPLOYED", "ATTORNEY"),
        ("A, B", "ACME LLC", "ATTY"): ("ACME LLC", "", "ATTORNEY"),
        ("A, B", "ACME LLC", "XXX"): ("ACME LLC", "", "XXX"),
        ("A, B", "ACME LLC", "PRIVATE"): ("ACME LLC", "", ""),
        ("A, B", "ACME LLC", "LAW"): ("ACME LLC", "", "LAW"),
        ("A, B", "SELF", "MED"): ("", "SELF-EMPLOYED", "MED"),
        ("A, B", "", "RETIRED TEACHER"): ("", "RETIRED", "TEACHER"),
        ("A, B", "UCLA RETIRED", "PROFESSOR"): ("UCLA", "RETIRED", "PROFESSOR"),
        ("A, B", "HOUSEWIFE", ""): ("", "NOT EMPLOYED", ""),
        ("A, B", "NONE", "HOMEMAKER"): ("", "NOT EMPLOYED", "HOMEMAKER"),
        ("A, B", "SELF EMPLOYEED", ""): ("", "SELF-EMPLOYED", ""),
        ("A, B", "ACME LLC", "INDEPENDENT CONTRACTOR"): ("ACME LLC", "SELF-EMPLOYED", "INDEPENDENT CONTRACTOR"),
        ("A, B", "SELF", "RETIRED"): ("", "RETIRED", "RETIRED"),
        ("A, B", "HOUSEWIFE", "RETIRED"): ("", "RETIRED", "RETIRED"),
        ("A, B", "VOLUNTEER", "VOLUNTEER"): ("", "", "VOLUNTEER"),
        ("A, B", "MEDICAL", "MEDICAL"): ("", "", "MEDICAL"),
        ("A, B", "REAL ESTATE", "REAL ESTATE"): ("", "", "REAL ESTATE"),
        ("A, B", "REAL ESTATE MANAGEMENT", "SKY MANAGEMENT CORPORATION"): (
            "SKY MANAGEMENT",
            "",
            "REAL ESTATE MANAGEMENT",
        ),
        ("A, B", "NOT PROVIDING", "NOT PROVIDING"): ("", "", ""),
        ("A, B", "NOT PROVIDING", "ENGINEER"): ("", "", "ENGINEER"),
        ("A, B", "GARTNER", "ANALYST"): ("GARTNER", "", "ANALYST"),
        ("A, B", "PARTNER", ""): ("", "", "PARTNER"),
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

    reviewed_rules = rule_rows.work_rules(("GE", "GE"))
    values = ["43209876", "A@B.COM", "NM", "GE", "ACME LLC"]
    assert [work.read_box(value, True, reviewed_rules).company for value in values] == ["", "", "", "GE", "ACME LLC"]
    assert [work.read_box(value, False, reviewed_rules).job for value in values] == ["", "", "", "", "ACME LLC"]


@pytest.mark.parametrize(
    ("filed", "read"),
    [
        (("GALICI, SR., DR. VINCENT", "DR. VINCENT", "GALICI, SR."), ("GALICI, VINCENT", "VINCENT", "GALICI")),
        (("POLLOCK MD, TODD", "TODD", "POLLOCK MD"), ("POLLOCK, TODD", "TODD", "POLLOCK")),
        (("GERENRAICH, DPM, KENNY", "KENNY", "GERENRAICH, DPM"), ("GERENRAICH, KENNY", "KENNY", "GERENRAICH")),
        (("YOUNGMAN, CARL M.", "CARL M.", "YOUNGMAN"), ("YOUNGMAN, CARL M", "CARL M", "YOUNGMAN")),
        (("BERGER, J.R.", "J.R.", "BERGER"), ("BERGER, J R", "J R", "BERGER")),
        (("OSHER, LOREN MARK", "LOREN", "OSHER"), ("OSHER, LOREN MARK", "LOREN MARK", "OSHER")),
        (
            ("ELLIOTT FELSON, ELLIOTT FELSON", "ELLIOTT FELSON", "ELLIOTT FELSON"),
            ("FELSON, ELLIOTT", "ELLIOTT", "FELSON"),
        ),
        (("MOND, MRS", "MRS", "MOND"), ("MOND, MRS", "", "MOND")),
        (("DE TOLEDO, PHILIP", "PHILIP", "DE TOLEDO"), ("DE TOLEDO, PHILIP", "PHILIP", "DE TOLEDO")),
        (("CHALME'', RAYMOND", "RAYMOND", "CHALME''"), ("CHALME', RAYMOND", "RAYMOND", "CHALME'")),
        (("SMITH, JOHN", "JOHN", "SMITH, IV"), ("SMITH, JOHN", "JOHN", "SMITH")),
        (("SMITH IV, JOHN", "JOHN", "SMITH IV"), ("SMITH IV, JOHN", "JOHN", "SMITH IV")),
    ],
)
def test_a_name_is_read_once_from_its_three_boxes(filed, read):
    assert names.read_name(*filed) == read


def test_reviewed_filing_cells_replace_or_clear():

    rows = rule_rows.filing_corrections(
        {"sub_id": "10", "contributor_employer": "Smith & Jones, LLC", "source": "test"},
        {"sub_id": "11", "contributor_employer": "[CLEAR]", "source": "test"},
        dict.fromkeys(rules.RULE_FILES["filing_corrections.csv"][0].split(), "OTHER") | {"sub_id": "13"},
    )
    df = pd.DataFrame({"sub_id": ["10", "11", "1"], "contributor_employer": "FILED", "contributor_occupation": "JOB"})
    rules.apply_filing_corrections(df, rows)
    assert df["contributor_employer"].fillna("").tolist() == ["Smith & Jones, LLC", "", "FILED"]
    assert df["contributor_occupation"].tolist() == ["JOB"] * 3


def test_a_corrected_occupation_takes_its_own_category_unless_the_row_gives_one():

    rows = rule_rows.filing_corrections(
        {"sub_id": "1", "contributor_occupation": "ATTY", "contributor_employer": "ACME LLC"},
        {"sub_id": "2", "contributor_occupation": "ATTY", "occupation_category": "OTHER"},
    )
    df = pd.DataFrame(
        {"sub_id": ["1", "2", "3"], "contributor_occupation": "FILER", "contributor_employer": "ACME LLC"}
    )
    df = df.assign(entity_type="INDIVIDUAL", contributor_first_name="", contributor_last_name="")
    rules.apply_filing_corrections(df, rows)
    work.read_work(df, _work(), rules.get_reviewed_categories(rows))
    assert df["contributor_occupation"].tolist() == ["ATTORNEY", "ATTORNEY", "FILER"]
    assert df["occupation_category"].tolist() == ["LEGAL", "OTHER", ""]


def _previous_employers_of(filings, reviewed_rows="", row_order=None):
    """Run previous_employers on these filings."""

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
    df["employer_status"] = [filing[2] for filing in filings]
    retired = df["employer_status"].eq("retired")
    df["contributor_employer"] = df["contributor_employer"].where(df["employer_status"].ne("not_employed"), "")
    df.loc[retired, "contributor_employer"] = df.loc[retired, "previous_employer"]
    if row_order is not None:
        df = df.loc[row_order]
    reviewed = tuple(rule_rows.rule_rows("filing_corrections.csv", *written))
    company = df["contributor_employer"].fillna("")
    return work.find_previous_employers(df, company, df["employer_status"], reviewed, rule_rows.work_rules())


def test_previous_employer_comes_from_an_earlier_filing_never_a_later_one():
    filings = [
        ("epstein", "2024-02-10", "", "MAGIC", "", "confirmed"),
        ("epstein", "2024-05-21", "retired", "RETIRED", "", "confirmed"),
        ("epstein", "2025-09-28", "not_employed", "NOT EMPLOYED", "", "confirmed"),
        ("epstein", "2025-10-01", "retired", "RETIRED", "", "confirmed"),
        ("adler", "2022-03-21", "retired", "RETIRED", "", "confirmed"),
        ("adler", "2023-06-01", "", "ACME", "", "confirmed"),
        ("adler", "2025-01-10", "retired", "RETIRED", "", "confirmed"),
    ]
    found = _previous_employers_of(filings)
    assert found[1] == "MAGIC"
    assert found[3] == "MAGIC"
    assert found[4] == ""
    assert found[6] == "ACME"
    assert (found[[0, 2, 5]] == "").all()


def test_a_retired_filing_keeps_the_company_it_names_when_the_donor_works_later():
    filings = [
        ("shamah", "2023-05-22", "", "OLD FIRM", "", "confirmed"),
        ("shamah", "2024-02-13", "retired", "RETIRED", "FIT FOR LIFE", "confirmed"),
        ("shamah", "2024-03-08", "retired", "RETIRED", "", "confirmed"),
        ("shamah", "2024-10-22", "", "NEW FIRM", "", "confirmed"),
    ]
    found = _previous_employers_of(filings)
    assert found[1] == "FIT FOR LIFE"
    assert found[2] == "FIT FOR LIFE"


def test_a_reviewed_previous_employer_wins_on_every_retired_filing():
    filings = [
        ("storch", "2022-06-23", "retired", "RETIRED", "", "confirmed"),
        ("storch", "2022-09-16", "", "ARISE", "", "confirmed"),
        ("storch", "2024-03-05", "retired", "RETIRED", "NAMED HERE", "confirmed"),
        ("cleared", "2022-01-01", "", "TIGER", "", "confirmed"),
        ("cleared", "2023-01-01", "retired", "RETIRED", "", "confirmed"),
    ]
    rows = "1002,STORCH,ARISE CAPITAL PARTNERS,test,\n1004,CLEARED,[CLEAR],test,\n"
    found = _previous_employers_of(filings, rows)
    assert found[0] == "ARISE CAPITAL PARTNERS"
    assert found[2] == "ARISE CAPITAL PARTNERS"
    assert found[4] == ""


def test_a_held_donor_keeps_only_what_its_own_filing_names():
    filings = [
        ("meyers", "2022-01-01", "", "ACME", "", "held"),
        ("meyers", "2023-01-01", "retired", "RETIRED", "", "held"),
        ("meyers", "2024-01-01", "retired", "RETIRED", "OWN FIRM", "held"),
    ]
    found = _previous_employers_of(filings)
    assert found[1] == ""
    assert found[2] == "OWN FIRM"


def test_two_filings_on_one_day_give_the_same_answer_in_any_row_order():
    filings = [
        ("calmas", "2026-08-08", "", "NPS RENT ASSURANCE", "", "confirmed"),
        ("calmas", "2026-09-08", "", "OTHER FIRM", "", "confirmed"),
        ("calmas", "2026-09-08", "retired", "RETIRED", "", "confirmed"),
    ]
    found = _previous_employers_of(filings)
    reordered = _previous_employers_of(filings, row_order=[2, 1, 0])
    assert found[2] == "OTHER FIRM"
    assert reordered[2] == "OTHER FIRM"


def test_reading_a_cleaned_name_again_changes_nothing():

    filed = pd.read_csv(build_golden.SAMPLE_RAW, dtype=str, keep_default_na=False)
    columns = ["contributor_name", "contributor_first_name", "contributor_last_name"]
    filed_names = set(zip(*(filed[column].str.upper() for column in columns), strict=True))
    assert len(filed_names) > 1000
    for name in filed_names:
        once = names.read_name(*name)
        assert names.read_name(*once) == once, name
        assert "." not in "".join(once), name


def test_a_missing_value_is_written_in_no_other_list():

    rows = common.read_rows(paths.WORDS)
    missing = {row["word"] for row in rows if row["list"] == "missing_values"}
    elsewhere = {(row["list"], row["word"]) for row in rows if row["list"] != "missing_values"}
    assert not {(name, word) for name, word in elsewhere if word in missing}


def test_a_reviewed_name_row_gives_the_name_and_the_type_else_the_fec_code():

    reviewed_rules = rule_rows.name_rules(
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
            "sub_id": ["1", "2", "3", "4", "5", "6", "7"],
            "contributor_name": [
                "BANK, FIRST CENTRAL",
                "SCHIFF FOR CONGRESS",
                "GAFFEN, YEHDUI",
                "HDS HERCULES",
                "SMITH, JOHN",
                "KRAFT GROUP LLC",
                "BANK, ELLYN",
            ],
            "contributor_first_name": ["FIRST CENTRAL", None, "YEHDUI", None, "JOHN", None, "ELLYN"],
            "contributor_last_name": ["BANK", None, "GAFFEN", None, "SMITH", None, "BANK"],
            "contributor_employer": ["SELF", None, "ACME", None, None, None, None],
            "contributor_occupation": ["BANKER", None, "CEO", None, None, None, None],
            "fec_entity_type": ["IND", "PAC", "IND", "PAC", "CAN", "ORG", None],
        }
    )
    names.read_names(df, reviewed_rules, rule_rows.company_names())
    assert df["contributor_name"].tolist()[:4] == [
        "FIRST CENTRAL SAVINGS BANK",
        "SCHIFF FOR SENATE",
        "GAFFEN, YEHUDI",
        "HDS HERCULES",
    ]
    types = ["ORGANIZATION", "COMMITTEE/PAC", "INDIVIDUAL", "ORGANIZATION", "INDIVIDUAL", "ORGANIZATION"]
    assert df["entity_type"].tolist()[:6] == types
    assert pd.isna(df.at[6, "entity_type"])
    assert (
        pd.isna(df.at[0, "contributor_first_name"])
        and df.at[0, "contributor_last_name"] == df.at[0, "contributor_name"]
    )
    assert df.at[2, "contributor_first_name"] == "YEHUDI"


def test_a_name_row_cannot_give_a_person_type():
    with pytest.raises(ValueError, match="line 2 has the unknown entity_type 'INDIVIDUAL'"):
        rule_rows.name_rules({"action": "name_fix", "name_a": "A", "canonical_name": "B", "entity_type": "INDIVIDUAL"})
