"""Tests of the cleaning stage.

Names, entity types, work fields, categories and filing corrections.
"""

import csv
import io

import pandas as pd
import pytest

from fec.cleaning import pipeline as cleaning_pipeline
from fec.cleaning.work.company_names import canonicalize_current_employers
from fec.common.columns import CLEAN_COLUMNS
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
            # The working column clean_and_match leaves for resolve_employers.
            "_work_status": [""],
        }
    )
    monkeypatch.setattr(cleaning_pipeline, "CLEANED_CSV", output)
    monkeypatch.setattr(cleaning_pipeline, "read_pipeline_csv", lambda path: cleaned.copy())
    monkeypatch.setattr(cleaning_pipeline, "QUALITY_GATES_JSON", tmp_path / "quality_gates.json")
    monkeypatch.setattr(cleaning_pipeline, "read_rules", no_rules)
    monkeypatch.setattr(cleaning_pipeline, "clean_and_match", lambda df, rules, **_dirs: df)
    monkeypatch.setattr(
        cleaning_pipeline,
        "run_quality_gates",
        lambda df, rules: {"passed": False, "checks": {}, "issues": ["1 rows with a missing amount"]},
    )

    with pytest.raises(SystemExit):
        cleaning_pipeline.main()

    assert output.read_text(encoding="utf-8") == "previous good file\n"
    assert (tmp_path / "quality_gates.json").exists()


def test_reviewed_company_names_rewrite_short_and_misspelt_employers():
    df = pd.DataFrame(
        {
            "entity_type": ["INDIVIDUAL"] * 6,
            "contributor_employer": ["SPGI", "NMRK", "JPMC", "C21 STORES", "ABINITIO SOFTWARE", "SOFTERWARE"],
            "sub_id": [str(number) for number in range(6)],
            "donor_key": [str(number) for number in range(6)],
            "identity_status": ["confirmed"] * 6,
            "two_year_transaction_period": ["2026"] * 6,
            "_short_employer": [None] * 6,
        }
    )
    reviewed = company_names(
        ("SPGI", "S&P GLOBAL"),
        ("C21 STORES", "CENTURY 21 STORES"),
        ("ABINITIO SOFTWARE", "AB INITIO SOFTWARE"),
    )
    canonicalize_current_employers(df, reviewed)
    assert df["contributor_employer"].tolist() == [
        "S&P GLOBAL",
        "NMRK",
        "JPMC",
        "CENTURY 21 STORES",
        "AB INITIO SOFTWARE",
        "SOFTERWARE",
    ]


def test_employer_names_write_and_for_ampersand():
    from fec.cleaning.work.company_names import reviewed_employer_name

    reviewed = company_names(
        ("SPGI", "S&P GLOBAL"),
        ("GREENBERG TRAURIG PA", "GREENBERG TRAURIG", "spelling"),
        ("GOLDMAN SACHS & CO", "GOLDMAN SACHS", "spelling"),
    )
    # A filed & becomes AND; a reviewed name keeps a glued & (S&P GLOBAL).
    assert reviewed_employer_name("ZORVAL & TARQUIN", reviewed) == "ZORVAL AND TARQUIN"
    assert reviewed_employer_name("Latham & Watkins", reviewed) == "LATHAM AND WATKINS"
    assert reviewed_employer_name("AT&T", reviewed) == "AT AND T"
    assert reviewed_employer_name("SPGI", reviewed) == "S&P GLOBAL"
    # A reviewed legal-form-only rule joins spellings of one firm.
    assert reviewed_employer_name("GREENBERG TRAURIG, P.A.", reviewed) == "GREENBERG TRAURIG"
    assert reviewed_employer_name("GOLDMAN, SACHS & CO", reviewed) == "GOLDMAN SACHS"


def test_word_lists_are_well_formed():
    import csv

    from fec.common.settings import WORDS_CSV

    with open(WORDS_CSV, encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    assert rows[0] == ["list", "word", "means", "note"]
    # A note with a comma must be quoted, or the reader loses its second half.
    assert all(len(row) == 4 for row in rows)
    listed = [(name, word, means) for name, word, means, _note in rows[1:]]
    assert len(listed) == len(set(listed)), "a word is written twice in one list"


def test_a_mistyped_list_name_is_an_error_not_an_empty_list():
    from fec.common.words import ordered_words, words

    assert "RETIRED" in words("status_words")
    with pytest.raises(KeyError, match="no list named retierd_words"):
        ordered_words("retierd_words")


def test_each_legal_form_is_written_once_with_its_source():
    from fec.common.words import FIRM_WORDS, LEGAL_FORMS, LEGAL_FORMS_NEVER_WORDS, LEGAL_SUFFIX_RE, word_rows

    rows = word_rows("legal_forms")
    assert {row["word"] for row in rows} == set(LEGAL_FORMS)
    assert all(row["note"] for row in rows), "a legal form without its source"
    # Every other list of legal forms is built from this one.
    assert set(LEGAL_FORMS) <= FIRM_WORDS
    assert {"LLC", "INC"} <= LEGAL_FORMS_NEVER_WORDS
    assert not {"CO", "PA"} & LEGAL_FORMS_NEVER_WORDS
    assert LEGAL_SUFFIX_RE.sub("", "ACME, L.L.C.") == "ACME"
    assert LEGAL_SUFFIX_RE.sub("", "ACME PAC, INC.") == "ACME PAC"
    # CO stays: a name the FEC cut short often ends in it. Dotted letters are not split.
    assert LEGAL_SUFFIX_RE.sub("", "CHAMBER OF CO") == "CHAMBER OF CO"
    assert LEGAL_SUFFIX_RE.sub("", "A.L.P.") == "A.L.P."


def test_spellings_apart_only_by_the_or_a_legal_form_share_a_key():
    from fec.cleaning.work.company_names import company_spelling_key

    assert company_spelling_key("The Viterbi Group, LLC") == company_spelling_key("VITERBI GROUP") == "VITERBI GROUP"
    assert company_spelling_key("ADVOCATE BROKERAGE CORP") == company_spelling_key("ADVOCATE BROKERAGE INC.")
    # A legal form alone is a name, and other words keep names apart.
    assert company_spelling_key("LLC") == "LLC"
    assert company_spelling_key("VITERBI GROUP") != company_spelling_key("VITERBI CAPITAL GROUP")
    # A legal form inside a word is part of the word.
    assert company_spelling_key("HOTELS UNLIMITED") == "HOTELS UNLIMITED"
    assert company_spelling_key("CITY AND COUNTY OF SAN FRANCISCO") == "CITY AND COUNTY OF SAN FRANCISCO"


def test_company_evidence_levels():
    from fec.cleaning.work.company_evidence import Filings, company_evidence_level

    values = pd.Series(
        [
            "ACME, L.L.C.",
            "KIRKLAND & ELLIS LLP",
            "BROWN & BROWN",
            "REAL ESTATE",
            "INVESTMENT PORTFOLIO MANAGER",
            "VENTURE CAPITALIST",
            "CHAIRMAN AND CEO",
            "DIRECTOR OF POLICY",
            "CRESCENT REALTY ADVISORS",
            "ZORVAL CAPITAL",
            "ZORVAL & TARQUIN",
            "WEALTH MANAGEMENT",
            "MEDSTAR HEALTH",
            "MATTEL",
            "",
        ]
    )
    # A rename row proves BROWN AND BROWN is a company; the occupation table says what is a job.
    rules = work(("BROWN + BROWN", "BROWN AND BROWN"), categories=WORK_CATEGORIES)
    assert values.map(lambda text: company_evidence_level(text, rules)).tolist() == [
        "legal_form",
        "legal_form",
        "reviewed",
        "job",
        "job",
        "job",
        "job",
        "job",
        "named_org",
        "named_org",
        "named_org",
        "job",
        "named_org",
        "unknown",
        "",
    ]

    # Other donors filing the value as their employer lifts an unknown name.
    employers = pd.Series(["MATTEL", "MATTEL", "MATTEL", "REAL ESTATE MANAGEMENT", "REAL ESTATE MANAGEMENT", "ME"])
    filers = pd.Series(["A", "B", "C", "D", "E", "F"])
    filings = Filings(filers, employers)
    assert [filings.level(text, 2, rules) for text in ("MATTEL", "REAL ESTATE MANAGEMENT", "ME")] == [
        "frequent",
        "job",
        "unknown",
    ]


def test_entity_type_from_committee_signal_and_company_evidence():
    from fec.cleaning.entity_types import classify_entities, is_committee_name

    names = [
        "BANK, ELLYN",
        "KAHAN TRUST, DAVID",
        "BRITT FOR ALABAMA INC, KATIE MS.",
        "SUNPAC, SUNPAC",
        "AMALGAMATED BANK",
        "KRAFT GROUP LLC",
        "CLEVELAND BUILDING AND CONSTRUCTION TRADES COUNCIL",
        "SMITH, JOHN",
        # The filer's own flag keeps a person whose name box holds an organisation word.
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
    # No FEC type for these filings: the type is read from the name and the employer.
    df["fec_entity_type"] = None

    classify_entities(df, work(categories=WORK_CATEGORIES))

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


def test_split_retired_reads_every_spelling():
    from fec.cleaning.work.retired import split_retired

    assert split_retired("RETIRED") == (True, "")
    assert split_retired("TETIRED") == (True, "")
    assert split_retired("SEMI-RETIRED") == (True, "")
    assert split_retired("RETIRED FROM DAIICHI SANKYO") == (True, "DAIICHI SANKYO")
    assert split_retired("RETIRED - ORACLE") == (True, "ORACLE")
    assert split_retired("UCLA RETIRED") == (True, "UCLA")
    assert split_retired("PHYSICIAN, RETIRED") == (True, "PHYSICIAN")
    assert split_retired("RETIRED ATTORNEY") == (True, "ATTORNEY")
    assert split_retired("I'M RETIRED") == (True, "I'M")
    assert split_retired("RETIREDPHYSICIAN") == (True, "PHYSICIAN")
    # RETIRED inside one part qualifies that part only: the role before it is current.
    assert split_retired("OFFICE MANAGER, RETIRED NURSE") == (False, "OFFICE MANAGER")
    assert split_retired("VOLUNTEER (RETIRED ATTORNEY)") == (False, "VOLUNTEER")
    assert split_retired("ARBITRATOR/RETIRED JUDGE") == (False, "ARBITRATOR")
    assert split_retired("HOMEMAKER/WIFE OF RETIRED MILITARY MEM") == (False, "HOMEMAKER")
    assert split_retired("SELF, RETIRED TEACHER") == (True, "SELF, TEACHER")
    assert split_retired("TEACHER NOW RETIRED CONSULTANT") == (True, "TEACHER NOW CONSULTANT")
    assert split_retired("RETIREMENT PLANNER") == (False, "RETIREMENT PLANNER")
    assert split_retired("BOARD OF RETIRED") == (False, "BOARD OF RETIRED")
    assert split_retired("ACME LLC") == (False, "ACME LLC")


def test_read_retired_keeps_job_and_company():
    from fec.cleaning.work.retired import read_retired

    rules = work(categories=WORK_CATEGORIES)
    # (employer, occupation) -> (employer, occupation, former company, said retired)
    assert read_retired("RETIRED FROM DAIICHI SANKYO", "RETIRED", rules) == (
        "RETIRED",
        "RETIRED",
        "DAIICHI SANKYO",
        True,
    )
    assert read_retired("RETIRE", "SOCIAL WORKER", rules) == ("RETIRED", "SOCIAL WORKER", "", True)
    assert read_retired("RETIRED TEACHER", "RETIRED", rules) == ("RETIRED", "TEACHER", "", True)
    assert read_retired("I'M RETIRED", "RETIRED", rules) == ("RETIRED", "RETIRED", "", True)
    assert read_retired("RETIRED", "RETIRED ATTORNEY", rules) == ("RETIRED", "ATTORNEY", "", True)
    assert read_retired("ACME LLC", "ENGINEER", rules) == ("ACME LLC", "ENGINEER", "", False)
    # a current role before a retired one: still working
    assert read_retired("STEVEN TENNENBAUM", "OFFICE MANAGER, RETIRED NURSE", rules) == (
        "STEVEN TENNENBAUM",
        "OFFICE MANAGER",
        "",
        False,
    )
    assert read_retired("", "VOLUNTEER (RETIRED ATTORNEY)", rules) == ("", "VOLUNTEER", "", False)
    # JAMS stays here; the donor step moves a retiree's company to previous_employer.
    assert read_retired("JAMS", "RETIRED JUDGE MEDIATOR", rules) == ("JAMS", "JUDGE MEDIATOR", "", True)


def test_split_self_marker_and_previous_employer():
    from fec.cleaning.work.work_fields import clean_box_text, company_named, split_self_marker

    assert split_self_marker("SELF - ACME LLC") == (True, "ACME LLC")
    assert split_self_marker("SELF; JACK A FRYDRYCH APLC") == (True, "JACK A FRYDRYCH APLC")
    assert split_self_marker("SELF EMPLOYED AND TOTAL REALTY") == (True, "TOTAL REALTY")
    assert split_self_marker("CONSULTANT (SELF-EMPLOYED)") == (True, "CONSULTANT")
    # SELF alone is a status spelling of occupations.csv, read before the marker is looked for.
    spelled = clean_box_text(pd.Series(["SELF", "SSELF"]), employer=True, occupations=_work().occupations)
    assert spelled.tolist() == ["SELF-EMPLOYED"] * 2
    assert split_self_marker("ACME LLC") == (False, "")
    rules = work(categories=WORK_CATEGORIES)
    assert company_named("SELF; JACK A FRYDRYCH APLC", rules) == "JACK A FRYDRYCH APLC"
    assert company_named("SELF - ROUND ROCK PERIODONTICS", rules) == "ROUND ROCK PERIODONTICS"
    assert company_named("SELF EMPLOYED; DENTIST", rules) == ""  # a trade, no company


def test_an_occupation_with_no_row_has_no_category():
    from fec.cleaning.work.occupations import categorize_occupations, category_of

    table = {"ATTORNEY": "LEGAL"}
    assert category_of("ATTORNEY", table) == "LEGAL"  # its row
    # No guess from a word (SURGEON) and no OTHER, which is a job that fits no category: no category until a row.
    assert category_of("PEDIATRIC CARDIAC SURGEON", table) == ""
    assert category_of("", table) == "NO OCCUPATION"  # no occupation filed is not a job that fits no category
    found = categorize_occupations(pd.Series([" attorney", "QUANTUM TOPOLOGIST"]), table)
    assert found.tolist() == ["LEGAL", ""]


def test_occupations_csv_reads_a_text_once_and_gives_one_job_one_category():
    from tests.rule_rows import occupations

    read = occupations(*WORK_OCCUPATION_ROWS)
    assert read.readings["ATTY"] == "ATTORNEY" and read.readings["PRIVATE"] == ""
    assert read.statuses == {"SELF": "SELF-EMPLOYED", "SSELF": "SELF-EMPLOYED", "UNEMPLOYED": "NOT EMPLOYED"}
    # A wording that is read again as another text: ATTY would read ATTORNEY, then ATTORNEY AT LAW.
    with pytest.raises(ValueError, match="read again"):
        occupations({"text": "ATTY", "occupation": "ATTORNEY"}, {"text": "ATTORNEY", "occupation": "ATTORNEY AT LAW"})
    # One job, two categories: ATTY shows ATTORNEY, whose own row says LEGAL.
    with pytest.raises(ValueError, match="two categories"):
        occupations(
            {"text": "ATTY", "occupation": "ATTORNEY", "category": "OTHER"}, {"text": "ATTORNEY", "category": "LEGAL"}
        )


def test_status_word_reads_a_slip_and_leaves_other_words():
    from fec.cleaning.work.status_spellings import status_word
    from fec.cleaning.work.work_fields import clean_box_text

    assert status_word("RETIERD") == "RETIRED"
    assert status_word("RETRIED") == "RETIRED"  # transposition
    assert status_word("SE;F EMPLOYED") == "SELF-EMPLOYED"  # a wrong key
    assert status_word("SELF-EMPLO") == "SELF-EMPLOYED"  # truncated
    assert status_word("NOT EMOLOYED") == "NOT EMPLOYED"
    assert status_word("HOUSE WIFE") == "HOUSEWIFE"
    assert status_word("RETIRED") == "RETIRED"  # itself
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
    # The slip is read where a work box is cleaned, in the form the tables use.
    read = _work().occupations
    employers = clean_box_text(pd.Series(["Self Employeed", "ACME LLC"]), employer=True, occupations=read)
    occupations = clean_box_text(pd.Series(["UN EMPLOYED", "RETIRED"]), employer=False, occupations=read)
    assert employers.tolist() == ["SELF-EMPLOYED", "ACME LLC"]
    assert occupations.tolist() == ["NOT EMPLOYED", "RETIRED"]


# Occupations the work tests read as listed in the occupation table, each with its category.
WORK_CATEGORIES = {
    "ATTORNEY": "LEGAL",
    "LAW": "LEGAL",
    "MEDICAL": "MEDICAL / HEALTHCARE",
    "REAL ESTATE": "REAL ESTATE",
    "REAL ESTATE MANAGEMENT": "REAL ESTATE",
    "VENTURE CAPITALIST": "FINANCE / INVESTMENT",
    "VOLUNTEER": "NONPROFIT / PHILANTHROPY",
    "WEALTH MANAGEMENT": "FINANCE / INVESTMENT",
}
# Rows of occupations.csv the work tests read: a status spelling, a text written out, a text that names no job.
WORK_OCCUPATION_ROWS = (
    {"text": "SELF", "occupation": "SELF-EMPLOYED", "status": "SELF-EMPLOYED"},
    {"text": "SSELF", "occupation": "SELF-EMPLOYED", "status": "SELF-EMPLOYED"},
    {"text": "UNEMPLOYED", "occupation": "NOT EMPLOYED", "status": "NOT EMPLOYED"},
    {"text": "ATTY", "occupation": "ATTORNEY", "category": "LEGAL"},
    {"text": "DR", "occupation": "DOCTOR"},
    {"text": "PRIVATE", "occupation": "[CLEAR]"},
    {"text": "COMPANY", "occupation": "[CLEAR]"},
)
# Company names the work tests read as reviewed: a company name, and a second spelling of one.
WORK_COMPANY_ROWS = (("WOLF, RIFKIN", "WOLF RIFKIN"), ("SKY MANAGEMENT CORPORATION", "SKY MANAGEMENT", "spelling"))


def _work():
    return work(*WORK_COMPANY_ROWS, categories=WORK_CATEGORIES, occupation_rows=WORK_OCCUPATION_ROWS)


def _read(rows):
    """(employer, occupation) as read for filings.

    Each filing is given as (name, filed employer, filed occupation).
    """
    from fec.cleaning.work.work_fields import read_work

    df = pd.DataFrame(rows, columns=["contributor_name", "contributor_employer", "contributor_occupation"])
    df["entity_type"] = "INDIVIDUAL"
    df["contributor_last_name"] = df["contributor_name"].str.split(", ").str[0]
    df["contributor_first_name"] = df["contributor_name"].str.split(", ").str[1]
    read_work(df, _work())
    # What the employer box reads: the company, or the work status read_work took out of it.
    employer = df["contributor_employer"].fillna("").where(df["_work_status"].eq(""), df["_work_status"])
    return list(zip(employer, df["contributor_occupation"].fillna("")))


def test_wrong_results_the_audit_of_2026_11_29_found():
    cases = {
        # a field in the employer box and the company in the occupation box are swapped back
        ("A, B", "REAL ESTATE MANAGEMENT", "SKY MANAGEMENT CORPORATION"): ("SKY MANAGEMENT", "REAL ESTATE MANAGEMENT"),
        # the same field in both boxes is the occupation, not lost
        ("A, B", "MEDICAL", "MEDICAL"): ("", "MEDICAL"),
        ("A, B", "REAL ESTATE", "REAL ESTATE"): ("", "REAL ESTATE"),
        # the same company in both boxes stays the employer
        ("A, B", "PLANNED ENERGY PARTNERS", "PLANNED ENERGY PARTNERS"): ("PLANNED ENERGY PARTNERS", ""),
        # the donor's own name in the text says self-employed only as a whole word
        ("LEE, AL", "ALLENCOMM", "ALLENCOMM"): ("ALLENCOMM", ""),
        ("MESSER, HAL", "MESSER VENTURES", "MESSER VENTURES"): ("MESSER VENTURES", "SELF-EMPLOYED"),
        # a refusal in other words names no employer, and leaves no occupation
        ("A, B", "NOT PROVIDING", "NOT PROVIDING"): ("", ""),
        ("A, B", "NOT SAYING", "ENGINEER"): ("", "ENGINEER"),
        ("A, B", "ACME LLC", "PRIVATE"): ("ACME LLC", ""),
    }
    assert dict(zip(cases, _read(list(cases)), strict=True)) == cases


def test_a_company_one_letter_from_a_job_noun_is_still_an_employer():
    from fec.cleaning.work.employer_status import is_real_employer

    # No slip of a job title is guessed: GARTNER is one letter from PARTNER and names a company.
    assert is_real_employer("GARTNER")
    assert not is_real_employer("PARTNER")
    assert not is_real_employer("NOT PROVIDING")


def test_a_field_is_kept_as_filed_not_written_out_as_a_job():
    from fec.cleaning.work.occupations import category_of

    # LAW was rewritten to LAWYER and MED to MEDICAL DOCTOR: jobs the filings do not name.
    assert _read([("A, B", "ACME LLC", "LAW"), ("A, B", "SELF", "MED")]) == [
        ("ACME LLC", "LAW"),
        ("SELF-EMPLOYED", "MED"),
    ]
    assert category_of("LAW", WORK_CATEGORIES) == "LEGAL"
    assert category_of("MED", WORK_CATEGORIES) == ""


def test_a_short_employer_is_named_only_by_a_rule_of_its_donor():
    from fec.cleaning.work.company_names import canonicalize_current_employers

    # TH is TEAMHEALTH for the donor of filing 4072420241978925735 only.
    reviewed = company_names(("TH", "TEAMHEALTH", "spelling", "4072420241978925735"))
    df = pd.DataFrame(
        {
            "sub_id": ["4072420241978925735", "1", "2"],
            "donor_key": ["cooper", "cooper", "someone else"],
            "entity_type": "INDIVIDUAL",
            "identity_status": "confirmed",
            "contributor_employer": [None, None, None],
            "_short_employer": ["TH", "TH", "TH"],
        }
    )
    canonicalize_current_employers(df, reviewed)
    assert df["contributor_employer"].fillna("").tolist() == ["TEAMHEALTH", "TEAMHEALTH", ""]
    # Read alone, two letters name nothing.
    assert _read([("A, B", "TH", "DR")]) == [("", "DOCTOR")]


def _employers_after_names(filings, reviewed=None):
    from fec.cleaning.work.company_names import canonicalize_current_employers

    df = pd.DataFrame(filings, columns=["donor_key", "contributor_employer"])
    df = df.assign(
        sub_id=[str(number) for number in range(len(df))],
        entity_type="INDIVIDUAL",
        identity_status="confirmed",
        _short_employer=None,
    )
    canonicalize_current_employers(df, reviewed or company_names())
    return df["contributor_employer"].tolist()


def test_donor_matching_compares_employers_by_whole_words():
    from fec.matching.name_compare import normalize_employer

    assert normalize_employer("The Acme Co.") == normalize_employer("ACME CORP") == "ACME"
    # " CO" and " INC" inside a word are letters of that word, not a legal form.
    assert normalize_employer("COHEN CONSULTING") == "COHEN CONSULTING"
    assert normalize_employer("FIRST INCOME FUND") == "FIRST INCOME FUND"


def _pairs_to_read(filings, reviewed=None):
    from fec.cleaning.work.company_names import own_spelling_pairs

    df = pd.DataFrame(filings, columns=["donor_key", "contributor_employer"])
    df = df.assign(
        sub_id=[str(number) for number in range(len(df))], entity_type="INDIVIDUAL", identity_status="confirmed"
    )
    found = own_spelling_pairs(df, reviewed or company_names())
    return [(name, other, apart) for _donor, name, other, apart in found]


def test_code_never_chooses_between_two_names_of_one_donor():
    # A slip, a legal form, a shorter name: each stays as filed, however often the donor files the other.
    filings = [("a", "ACUITY CAPITAL LLC")] * 3 + [("a", "ACUTIY CAPITAL LLC"), ("a", "ACUITY CAPITAL")]
    filings += [("b", "ARDEA")] * 5 + [("b", "ARDEA PARTNERS")]
    assert _employers_after_names(filings) == [name for _donor, name in filings]


def test_two_names_of_one_donor_that_may_be_one_company_are_listed_for_a_reviewed_row():
    filings = [("a", "ACUITY CAPITAL LLC")] * 3 + [("a", "ACUTIY CAPITAL LLC"), ("b", "ACUITY CAPITOL")]
    assert _pairs_to_read(filings) == [("ACUITY CAPITAL LLC", "ACUTIY CAPITAL LLC", "slip")]
    filings = [("a", "JASPER RIVER LLC")] * 2 + [("a", "JASPER RIVER"), ("b", "JASPER RIVER")]
    assert _pairs_to_read(filings) == [("JASPER RIVER", "JASPER RIVER LLC", "legal form")]
    # One name starts with every word of the other: a short form, a unit, a renamed firm or another firm.
    filings = [("a", "THE ARDEA LLC")] * 2 + [("a", "ARDEA PARTNERS LP"), ("a", "ARDEAN")]
    assert _pairs_to_read(filings) == [("ARDEA PARTNERS LP", "THE ARDEA LLC", "shorter name")]
    # A number is never a slip, a short name is too little to go on, and two donors prove nothing.
    filings = [("a", "STORE 12 OUTLET")] * 2 + [("a", "STORE 13 OUTLET")] + [("a", "TKB CO")] * 2 + [("a", "TK CO")]
    filings += [("b", "DELTA"), ("c", "DELTA GALIL")]
    assert _pairs_to_read(filings) == []


def test_a_pair_a_person_kept_apart_leaves_the_list():
    filings = [("a", "DELTA"), ("a", "DELTA GALIL")]
    assert _pairs_to_read(filings) == [("DELTA", "DELTA GALIL", "shorter name")]
    assert _pairs_to_read(filings, company_names(("DELTA", "DELTA GALIL", "apart"))) == []


def test_a_pair_kept_apart_for_one_donor_leaves_the_list_for_that_donor_only():
    # The row is anchored on filing 0, donor a: donor b's same pair is still listed.
    filings = [("a", "WELLS FARGO"), ("a", "WELLS FARGO ADVISORS"), ("b", "WELLS FARGO"), ("b", "WELLS FARGO ADVISORS")]
    reviewed = company_names(("WELLS FARGO", "WELLS FARGO ADVISORS", "apart", "0"))
    assert _pairs_to_read(filings, reviewed) == [("WELLS FARGO", "WELLS FARGO ADVISORS", "shorter name")]


def test_rules_that_contradict_each_other_stop_the_run():
    # A global row joins what another row keeps apart.
    with pytest.raises(ValueError, match="both join and keep apart"):
        company_names(("GOOGLE LLC", "GOOGLE", "spelling"), ("GOOGLE, LLC", "GOOGLE", "apart"))
    # A donor's row joins what a row keeps apart.
    reviewed = company_names(("DELTA", "DELTA GALIL", "apart"), ("DELTA", "DELTA GALIL", "spelling", "0"))
    with pytest.raises(ValueError, match="joins names kept apart"):
        _employers_after_names([("a", "DELTA")], reviewed)
    # A donor's row leads to another row of that donor instead of naming the last name.
    reviewed = company_names(("YS YECH", "YS TECH", "spelling", "0"), ("YS TECH", "YS TECH USA", "spelling", "0"))
    with pytest.raises(ValueError, match="leads to another row"):
        _employers_after_names([("a", "YS YECH"), ("a", "YS TECH")], reviewed)


def test_an_apart_row_joins_nothing():
    from fec.cleaning.work.company_names import reviewed_employer_name

    reviewed = company_names(("COMPASS", "COMPASS INC", "apart"))
    assert frozenset(("COMPASS", "COMPASS INC")) in reviewed.apart_for_everyone
    assert reviewed_employer_name("Compass, Inc.", reviewed) == "COMPASS INC"
    assert reviewed_employer_name("COMPASS", reviewed) == "COMPASS"


def test_the_status_is_read_from_either_box_and_the_box_keeps_a_company_only():
    from fec.cleaning.work.previous_employer import resolve_employers

    df = pd.DataFrame(
        {
            "sub_id": ["1", "2", "3", "4", "5", "6"],
            "donor_key": ["a", "b", "c", "d", "e", "f"],
            "identity_status": "confirmed",
            "entity_type": "INDIVIDUAL",
            "contributor_employer": [None, None, None, None, "ACME LLC", None],
            "_work_status": ["SELF-EMPLOYED", "", "RETIRED", "", "", "SELF-EMPLOYED"],
            "contributor_occupation": ["HOMEMAKER", "HOMEMAKER", "LAWYER", "RETIRED", "ATTORNEY", "ATTORNEY"],
            "occupation_category": ["HOMEMAKER", "HOMEMAKER", "LEGAL", "RETIRED", "LEGAL", "LEGAL"],
            "contribution_receipt_date": "2026-01-01",
            "previous_employer": "",
        }
    )
    resolve_employers(df, (), work(categories=WORK_CATEGORIES))
    # RETIRED beside LAWYER and RETIRED as the occupation are both retired; no status stays in the employer box.
    assert df["employer_status"].tolist() == [
        "not_employed",
        "not_employed",
        "retired",
        "retired",
        "active",
        "self_employed",
    ]
    assert df["contributor_employer"].fillna("").tolist() == ["", "", "", "", "ACME LLC", ""]


def test_work_fields_are_read_from_the_filed_pair():
    cases = {
        # each field on its own
        ("A, B", "SELF", "ATTORNEY"): ("SELF-EMPLOYED", "ATTORNEY"),
        ("A, B", "ACME LLC", "ATTY"): ("ACME LLC", "ATTORNEY"),
        ("A, B", "ACME LLC", "XXX"): ("ACME LLC", ""),
        ("A, B", "", "RETIRED TEACHER"): ("RETIRED", "TEACHER"),
        ("A, B", "UCLA RETIRED", "PROFESSOR"): ("RETIRED", "PROFESSOR"),
        # a status in one box fills the other
        ("A, B", "HOUSEWIFE", ""): ("NOT EMPLOYED", "HOMEMAKER"),
        # No status is written as the employer: HOMEMAKER gives the status (classify_employer_status).
        ("A, B", "NONE", "HOMEMAKER"): ("", "HOMEMAKER"),
        ("A, B", "SELF EMPLOYEED", ""): ("SELF-EMPLOYED", ""),
        # an employer that names none
        ("A, B", "NOTYOURBUSINESS", "NOTYOURBUSINESS"): ("", ""),
        ("A, B", "VOLUNTEER", "VOLUNTEER"): ("", "VOLUNTEER"),
        ("A, B", "43209876", "LIBRARIAN"): ("", "LIBRARIAN"),
        ("A, B", "A@B.COM", "ENGINEER"): ("", "ENGINEER"),
        ("A, B", "GE", "ENGINEER"): ("GE", "ENGINEER"),
        # a job in the employer box: swapped with a company, never a guessed SELF-EMPLOYED
        ("A, B", "ATTORNEY", "WOLF, RIFKIN"): ("WOLF RIFKIN", "ATTORNEY"),
        ("A, B", "CARDIOLOGIST", "CARDIOLOGY PC"): ("CARDIOLOGY PC", "CARDIOLOGIST"),
        ("A, B", "DESIGNER", "SELF-EMPLOYED"): ("SELF-EMPLOYED", "DESIGNER"),
        ("A, B", "ATTORNEY", ""): ("", "ATTORNEY"),
        ("A, B", "OWNER", ""): ("SELF-EMPLOYED", "OWNER"),
        ("A, B", "ATTORNEY", "RETIRED"): ("RETIRED", "ATTORNEY"),
        ("A, B", "CONSULTANT", "INVESTOR"): ("", "INVESTOR"),
        ("A, B", "CONSULTANT", "PROJECT MANAGEMENT CONSULTANT"): (
            "",
            "PROJECT MANAGEMENT CONSULTANT",
        ),
        ("A, B", "ATTORNEY", "ATTORNEY"): ("", "ATTORNEY"),
        # a company in the occupation box: the role stays, the company moves to an open employer
        ("A, B", "", "PRESIDENT, RELAY HUMAN CLOUD, INC"): ("RELAY HUMAN CLOUD INC", "PRESIDENT"),
        ("A, B", "BOXER PROPERTY CORP", "CEO AT ACME LLC"): ("BOXER PROPERTY CORP", "CEO AT ACME LLC"),
        ("A, B", "", "MD ANDERSON CANCER CENTER INC"): ("MD ANDERSON CANCER CENTER INC", ""),
        ("A, B", "ACME LLC", "PRESIDENT OF HEALTH TECH COMPANY"): (
            "ACME LLC",
            "PRESIDENT OF HEALTH TECH COMPANY",
        ),
        ("A, B", "SELF-EMPLOYED", "COMPANY"): ("SELF-EMPLOYED", ""),
        # the donor's own name is no employer, unless it carries a legal form
        ("DOE, JANE", "JANE DOE", "WRITER"): ("SELF-EMPLOYED", "WRITER"),
        ("DOE, JANE", "JANE DOE LLC", "WRITER"): ("JANE DOE LLC", "WRITER"),
        # the occupation is a name this donor files as their employer elsewhere
        ("BRUST, RANDY", "SELF-EMPLOYED", "CRESCENT REALTY ADVISORS"): (
            "CRESCENT REALTY ADVISORS",
            "",
        ),
        ("BRUST, RANDY", "CRESCENT REALTY ADVISORS", "REAL ESTATE"): (
            "CRESCENT REALTY ADVISORS",
            "REAL ESTATE",
        ),
    }
    assert dict(zip(cases, _read(list(cases)))) == cases


def test_placeholder_employers_are_one_list():
    from fec.cleaning.work.work_fields import names_no_employer

    values = ["43209876", "A@B.COM", "XXX", "NM", "GE", "N A", "PRIVATE", "ACME LLC"]
    assert [names_no_employer(v) for v in values] == [
        True,
        True,
        True,
        True,
        False,
        True,
        True,
        False,
    ]


def test_a_name_is_read_once_from_its_three_boxes():
    from fec.cleaning.contributor_names import read_name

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
    )  # no period, in the name and in its two boxes alike
    assert read_name("BERGER, J.R.", "J.R.", "BERGER") == ("BERGER, J R", "J R", "BERGER")
    assert read_name("OSHER, LOREN MARK", "LOREN", "OSHER") == (
        "OSHER, LOREN MARK",
        "LOREN MARK",
        "OSHER",
    )  # filed given names kept
    assert read_name("ELLIOTT FELSON, ELLIOTT FELSON", "ELLIOTT FELSON", "ELLIOTT FELSON") == (
        "FELSON, ELLIOTT",
        "ELLIOTT",
        "FELSON",
    )
    assert read_name("MOND, MRS", "MRS", "MOND") == (
        "MOND, MRS",
        "",
        "MOND",
    )  # a title is no first name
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
    from fec.cleaning.filing_corrections import apply_filing_corrections

    # A reviewed employer is read as a filed one is: & is AND, a reviewed name wins.
    rows = filing_corrections(
        {"sub_id": "10", "contributor_employer": "Smith & Jones, LLC", "source": "test"},
        {"sub_id": "11", "contributor_employer": "[CLEAR]", "source": "test"},
        {"sub_id": "12", "contributor_employer": "SPGI", "source": "test"},
        # A row may fill every column of the file.
        dict.fromkeys(RULE_FILES["filing_corrections.csv"][0].split(), "OTHER") | {"sub_id": "13"},
        company_rows=(("SPGI", "S&P GLOBAL"),),
    )
    df = pd.DataFrame({"sub_id": ["10", "11", "12", "1"], "contributor_employer": "FILED"})
    for column in rows.columns.drop("contributor_employer"):
        df[column] = "FILED"
    apply_filing_corrections(df, rows, {})
    assert df["contributor_employer"][0] == "SMITH AND JONES LLC"
    assert pd.isna(df["contributor_employer"][1])
    assert df["contributor_employer"][2] == "S&P GLOBAL"
    assert df["contributor_employer"][3] == "FILED"


def test_a_corrected_occupation_takes_its_own_category_unless_the_row_gives_one():
    from fec.cleaning.filing_corrections import apply_filing_corrections, build_filing_corrections

    reviewed = rule_rows(
        "filing_corrections.csv",
        {"sub_id": "1", "contributor_occupation": "ATTY", "contributor_employer": "ACME LLC", "source": "test"},
        {"sub_id": "2", "contributor_occupation": "ATTY", "occupation_category": "OTHER", "source": "test"},
    )
    df = pd.DataFrame({"sub_id": ["1", "2", "3"], "contributor_occupation": "FILER", "occupation_category": "SALES"})
    df["contributor_employer"] = "ACME LLC"
    apply_filing_corrections(df, build_filing_corrections(reviewed, _work()), WORK_CATEGORIES)
    assert df["contributor_occupation"].tolist() == ["ATTORNEY", "ATTORNEY", "FILER"]
    assert df["occupation_category"].tolist() == ["LEGAL", "OTHER", "SALES"]


def _previous_employers_of(filings, tmp_path, reviewed_rows="", row_order=None):
    """Run previous_employers on filings of (donor, date, status, employer, own company, identity)."""
    from fec.cleaning.work import previous_employer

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
    if row_order is not None:  # the same filings, with the same sub_ids, in another row order
        df, status = df.loc[row_order], status.loc[row_order]
    reviewed = tuple(rule_rows("filing_corrections.csv", *written))
    return previous_employer.previous_employers(df, status, reviewed, work())


def test_previous_employer_comes_from_an_earlier_filing_never_a_later_one(tmp_path):
    filings = [
        # MAGIC, then retired, then not employed: the earlier job is the former employer
        ("epstein", "2024-02-10", "active", "MAGIC", "", "confirmed"),
        ("epstein", "2024-05-21", "retired", "RETIRED", "", "confirmed"),
        ("epstein", "2025-09-28", "not_employed", "NOT EMPLOYED", "", "confirmed"),
        ("epstein", "2025-10-01", "retired", "RETIRED", "", "confirmed"),
        # retired, then a new job: the later job is not written back onto the earlier filing
        ("adler", "2022-03-21", "retired", "RETIRED", "", "confirmed"),
        ("adler", "2023-06-01", "active", "ACME", "", "confirmed"),
        ("adler", "2025-01-10", "retired", "RETIRED", "", "confirmed"),
    ]
    found = _previous_employers_of(filings, tmp_path)
    assert found[1] == "MAGIC"
    assert found[3] == "MAGIC"  # a NOT EMPLOYED filing between passes it on
    assert found[4] == ""
    assert found[6] == "ACME"
    assert (found[[0, 2, 5]] == "").all()  # only retired filings carry one


def test_a_retired_filing_keeps_the_company_it_names_when_the_donor_works_later(tmp_path):
    filings = [
        ("shamah", "2023-05-22", "active", "OLD FIRM", "", "confirmed"),
        ("shamah", "2024-02-13", "retired", "RETIRED", "FIT FOR LIFE", "confirmed"),
        ("shamah", "2024-03-08", "retired", "RETIRED", "", "confirmed"),
        ("shamah", "2024-10-22", "active", "NEW FIRM", "", "confirmed"),
    ]
    found = _previous_employers_of(filings, tmp_path)
    assert found[1] == "FIT FOR LIFE"  # its own company comes before the earlier job
    assert found[2] == "FIT FOR LIFE"  # an earlier retired filing's own company is carried on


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
    # on one day the lower sub_id comes first: the job of sub_id 1001 is before the retired 1002
    assert found[2] == "OTHER FIRM"
    assert reordered[2] == "OTHER FIRM"


def test_reading_a_cleaned_name_again_changes_nothing():
    from fec.cleaning.contributor_names import read_name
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
    # An apostrophe is no difference: the two names are listed.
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
    from fec.common.files import read_rows
    from fec.common.settings import WORDS_CSV

    rows = read_rows(WORDS_CSV)
    missing = {row["word"] for row in rows if row["list"] == "missing_values"}
    elsewhere = {(row["list"], row["word"]) for row in rows if row["list"] != "missing_values"}
    assert not {(name, word) for name, word in elsewhere if word in missing}


def test_a_legal_form_that_is_also_a_word_is_no_proof_of_a_company():
    from fec.cleaning.work.company_evidence import has_legal_form_token

    # legal_forms_also_words: PA is Pennsylvania, CO Colorado, PC a computer; LLC is a company only.
    filed = pd.Series(["SMITH, JOHN PA", "JONES CO", "DELL PC", "ACME LLC"])
    assert has_legal_form_token(filed).tolist() == [False, False, False, True]


def test_iv_ends_a_surname_only_after_a_comma():
    from fec.cleaning.contributor_names import read_name

    # endings_after_a_comma: SMITH, IV is the fourth; SMITH IV may be the name itself.
    assert read_name("SMITH, JOHN", "JOHN", "SMITH, IV") == ("SMITH, JOHN", "JOHN", "SMITH")
    assert read_name("SMITH IV, JOHN", "JOHN", "SMITH IV") == ("SMITH IV, JOHN", "JOHN", "SMITH IV")


def test_a_reviewed_name_row_gives_the_name_and_the_type():
    from fec.cleaning.contributor_names import apply_name_corrections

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
            "entity_type": ["INDIVIDUAL", "COMMITTEE/PAC", "INDIVIDUAL", "COMMITTEE/PAC"],
            "contributor_employer": ["SELF", None, "ACME", None],
            "contributor_occupation": ["BANKER", None, "CEO", None],
            "occupation_category": [None, None, None, None],
        }
    )
    apply_name_corrections(df, rules)
    assert df["contributor_name"].tolist() == [
        "FIRST CENTRAL SAVINGS BANK",
        "SCHIFF FOR SENATE",
        "GAFFEN, YEHUDI",
        "HDS HERCULES",
    ]
    assert df["entity_type"].tolist() == ["ORGANIZATION", "COMMITTEE/PAC", "INDIVIDUAL", "ORGANIZATION"]
    # An organisation has no employer or occupation; a person keeps theirs and takes the corrected name boxes.
    assert pd.isna(df.at[0, "contributor_employer"]) and df.at[2, "contributor_employer"] == "ACME"
    assert df.at[2, "contributor_first_name"] == "YEHUDI"


def test_a_name_row_cannot_give_a_person_type():
    with pytest.raises(ValueError, match="line 2 has the unknown entity_type 'INDIVIDUAL'"):
        name_rules({"action": "name_fix", "name_a": "A", "canonical_name": "B", "entity_type": "INDIVIDUAL"})
