"""Tests of the cleaning stage.

Names, entity types, work fields, categories and filing corrections.
"""

import pandas as pd
import pytest

from fec.cleaning import pipeline as cleaning_pipeline
from fec.cleaning.work.company_names import canonicalize_current_employers
from fec.common.columns import CLEAN_COLUMNS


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
    monkeypatch.setattr(cleaning_pipeline, "REPORTS_DIR", tmp_path)
    monkeypatch.setattr(cleaning_pipeline, "clean_and_match", lambda df, **_dirs: df)
    monkeypatch.setattr(
        cleaning_pipeline,
        "run_quality_gates",
        lambda df: {"passed": False, "checks": {}, "issues": ["1 rows with a missing amount"]},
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
    canonicalize_current_employers(df)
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

    # A filed & becomes AND; a reviewed name keeps a glued & (S&P GLOBAL).
    assert reviewed_employer_name("ZORVAL & TARQUIN") == "ZORVAL AND TARQUIN"
    assert reviewed_employer_name("Latham & Watkins") == "LATHAM AND WATKINS"
    assert reviewed_employer_name("AT&T") == "AT AND T"
    assert reviewed_employer_name("SPGI") == "S&P GLOBAL"
    # A reviewed legal-form-only rule joins spellings of one firm.
    assert reviewed_employer_name("GREENBERG TRAURIG, P.A.") == "GREENBERG TRAURIG"
    assert reviewed_employer_name("GOLDMAN, SACHS & CO") == "GOLDMAN SACHS"


def test_word_lists_are_well_formed():
    import csv

    from fec.vocabulary.tables import CONFIG_DIR

    with open(CONFIG_DIR / "word_lists.csv", encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    assert rows[0] == ["list", "word", "note"]
    # A note with a comma must be quoted, or the reader loses its second half.
    assert all(len(row) == 3 for row in rows)
    listed = [(name, word) for name, word, _note in rows[1:]]
    assert len(listed) == len(set(listed)), "a word is written twice in one list"


def test_a_mistyped_list_name_is_an_error_not_an_empty_list():
    from fec.vocabulary.tables import ordered_words, words

    assert "RETIRED" in words("status_words")
    with pytest.raises(KeyError, match="no list named retierd_words"):
        ordered_words("retierd_words")


def test_each_legal_form_is_written_once_with_its_source():
    from fec.vocabulary.legal_forms import FIRM_WORDS, LEGAL_FORMS, LEGAL_FORMS_NEVER_WORDS, LEGAL_SUFFIX_RE
    from fec.vocabulary.tables import CONFIG_DIR, read_rows

    rows = [row for row in read_rows(CONFIG_DIR / "word_lists.csv") if row["list"] == "legal_forms"]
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
    assert values.map(company_evidence_level).tolist() == [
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
    assert [filings.level(text, 2) for text in ("MATTEL", "REAL ESTATE MANAGEMENT", "ME")] == [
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

    classify_entities(df)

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

    # (employer, occupation) -> (employer, occupation, former company, said retired)
    assert read_retired("RETIRED FROM DAIICHI SANKYO", "RETIRED") == (
        "RETIRED",
        "RETIRED",
        "DAIICHI SANKYO",
        True,
    )
    assert read_retired("RETIRE", "SOCIAL WORKER") == ("RETIRED", "SOCIAL WORKER", "", True)
    assert read_retired("RETIRED TEACHER", "RETIRED") == ("RETIRED", "TEACHER", "", True)
    assert read_retired("I'M RETIRED", "RETIRED") == ("RETIRED", "RETIRED", "", True)
    assert read_retired("RETIRED", "RETIRED ATTORNEY") == ("RETIRED", "ATTORNEY", "", True)
    assert read_retired("ACME LLC", "ENGINEER") == ("ACME LLC", "ENGINEER", "", False)
    # a current role before a retired one: still working
    assert read_retired("STEVEN TENNENBAUM", "OFFICE MANAGER, RETIRED NURSE") == (
        "STEVEN TENNENBAUM",
        "OFFICE MANAGER",
        "",
        False,
    )
    assert read_retired("", "VOLUNTEER (RETIRED ATTORNEY)") == ("", "VOLUNTEER", "", False)
    # JAMS stays here; the donor step moves a retiree's company to previous_employer.
    assert read_retired("JAMS", "RETIRED JUDGE MEDIATOR") == ("JAMS", "JUDGE MEDIATOR", "", True)


def test_split_self_marker_and_previous_employer():
    from fec.cleaning.work.work_fields import company_named, split_self_marker

    assert split_self_marker("SELF - ACME LLC") == (True, "ACME LLC")
    assert split_self_marker("SELF; JACK A FRYDRYCH APLC") == (True, "JACK A FRYDRYCH APLC")
    assert split_self_marker("SELF EMPLOYED AND TOTAL REALTY") == (True, "TOTAL REALTY")
    assert split_self_marker("CONSULTANT (SELF-EMPLOYED)") == (True, "CONSULTANT")
    assert split_self_marker("SELF") == (True, "")
    assert split_self_marker("ACME LLC") == (False, "")
    assert company_named("SELF; JACK A FRYDRYCH APLC") == "JACK A FRYDRYCH APLC"
    assert company_named("SELF - ROUND ROCK PERIODONTICS") == "ROUND ROCK PERIODONTICS"
    assert company_named("SELF EMPLOYED; DENTIST") == ""  # a trade, no company


def test_an_unlisted_occupation_takes_the_category_of_its_last_listed_word():
    from fec.cleaning.work.occupation_categories import categorize_occupations, category_of

    assert category_of("ATTORNEY") == "LEGAL"  # in the table
    assert category_of("PEDIATRIC CARDIAC SURGEON") == "MEDICAL / HEALTHCARE"  # SURGEON
    assert category_of("QUANTUM TOPOLOGIST") == "OTHER"  # no listed word
    assert category_of("") == "NO OCCUPATION"  # no occupation filed is not a job that fits no category
    assert categorize_occupations(pd.Series([" attorney", "QUANTUM TOPOLOGIST"])).tolist() == ["LEGAL", "OTHER"]


def test_every_category_in_the_tables_is_a_known_category():
    from fec.vocabulary.work_words import OCCUPATION_CATEGORIES, OCCUPATION_CATEGORY_WORDS, VALID_CATEGORIES

    assert set(OCCUPATION_CATEGORIES.values()) <= VALID_CATEGORIES
    assert set(OCCUPATION_CATEGORY_WORDS.values()) <= VALID_CATEGORIES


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
    employers = clean_box_text(pd.Series(["Self Employeed", "ACME LLC"]), employer=True)
    occupations = clean_box_text(pd.Series(["UN EMPLOYED", "RETIRED"]), employer=False)
    assert employers.tolist() == ["SELF-EMPLOYED", "ACME LLC"]
    assert occupations.tolist() == ["NOT EMPLOYED", "RETIRED"]


def _read(rows):
    """(employer, occupation) as read for filings.

    Each filing is given as (name, filed employer, filed occupation).
    """
    from fec.cleaning.work.work_fields import read_work

    df = pd.DataFrame(rows, columns=["contributor_name", "contributor_employer", "contributor_occupation"])
    df["entity_type"] = "INDIVIDUAL"
    df["contributor_last_name"] = df["contributor_name"].str.split(", ").str[0]
    df["contributor_first_name"] = df["contributor_name"].str.split(", ").str[1]
    read_work(df)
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
    from fec.cleaning.work.occupation_categories import category_of

    # LAW was rewritten to LAWYER and MED to MEDICAL DOCTOR: jobs the filings do not name.
    assert _read([("A, B", "ACME LLC", "LAW"), ("A, B", "SELF", "MED")]) == [
        ("ACME LLC", "LAW"),
        ("SELF-EMPLOYED", "MED"),
    ]
    assert category_of("LAW") == "LEGAL"
    assert category_of("MED") == "OTHER"


def test_a_short_employer_is_named_only_by_a_rule_of_its_donor():
    from fec.cleaning.work.company_names import canonicalize_current_employers

    # TH is TEAMHEALTH for the donor of filing 4072420241978925735 (data/rules/employer_name_rules.csv).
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
    canonicalize_current_employers(df)
    assert df["contributor_employer"].fillna("").tolist() == ["TEAMHEALTH", "TEAMHEALTH", ""]
    # Read alone, two letters name nothing.
    assert _read([("A, B", "TH", "DR")]) == [("", "DOCTOR")]


def _employers_after_names(filings):
    from fec.cleaning.work.company_names import canonicalize_current_employers

    df = pd.DataFrame(filings, columns=["donor_key", "contributor_employer"])
    df = df.assign(
        sub_id=[str(number) for number in range(len(df))],
        entity_type="INDIVIDUAL",
        identity_status="confirmed",
        _short_employer=None,
    )
    canonicalize_current_employers(df)
    return df["contributor_employer"].tolist()


def test_donor_matching_compares_employers_by_whole_words():
    from fec.matching.name_compare import normalize_employer

    assert normalize_employer("The Acme Co.") == normalize_employer("ACME CORP") == "ACME"
    # " CO" and " INC" inside a word are letters of that word, not a legal form.
    assert normalize_employer("COHEN CONSULTING") == "COHEN CONSULTING"
    assert normalize_employer("FIRST INCOME FUND") == "FIRST INCOME FUND"


def _pairs_to_read(filings):
    from fec.cleaning.work.company_names import own_spelling_pairs

    df = pd.DataFrame(filings, columns=["donor_key", "contributor_employer"])
    df = df.assign(
        sub_id=[str(number) for number in range(len(df))], entity_type="INDIVIDUAL", identity_status="confirmed"
    )
    return [(name, other, apart) for _donor, name, other, apart in own_spelling_pairs(df)]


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


def test_a_pair_a_person_kept_apart_leaves_the_list(monkeypatch):
    from fec.cleaning.work import company_names

    filings = [("a", "DELTA"), ("a", "DELTA GALIL")]
    assert _pairs_to_read(filings) == [("DELTA", "DELTA GALIL", "shorter name")]
    monkeypatch.setattr(company_names, "APART_FOR_EVERYONE", {frozenset(("DELTA", "DELTA GALIL"))})
    assert _pairs_to_read(filings) == []


def test_a_pair_kept_apart_for_one_donor_leaves_the_list_for_that_donor_only(monkeypatch):
    from fec.cleaning.work import company_names

    # The row is anchored on filing 0, donor a: donor b's same pair is still listed.
    filings = [("a", "WELLS FARGO"), ("a", "WELLS FARGO ADVISORS"), ("b", "WELLS FARGO"), ("b", "WELLS FARGO ADVISORS")]
    monkeypatch.setattr(
        company_names, "_APART_FOR_ONE_DONOR", [("0", frozenset(("WELLS FARGO", "WELLS FARGO ADVISORS")))]
    )
    assert _pairs_to_read(filings) == [("WELLS FARGO", "WELLS FARGO ADVISORS", "shorter name")]


def test_rules_that_contradict_each_other_stop_the_run(monkeypatch):
    from fec.cleaning.work import company_names

    # A global row joins what another row keeps apart.
    with pytest.raises(ValueError, match="both join and keep apart"):
        company_names._check_names_kept_apart({"GOOGLE LLC": "GOOGLE"}, {frozenset(("GOOGLE LLC", "GOOGLE"))})
    # A donor's row joins what a row keeps apart.
    monkeypatch.setattr(company_names, "APART_FOR_EVERYONE", {frozenset(("DELTA", "DELTA GALIL"))})
    monkeypatch.setattr(company_names, "_SCOPED_RULES", [("0", "DELTA", "DELTA GALIL")])
    with pytest.raises(ValueError, match="joins names kept apart"):
        _employers_after_names([("a", "DELTA")])
    # A donor's row leads to another row of that donor instead of naming the last name.
    rows = [("0", "YS YECH", "YS TECH"), ("0", "YS TECH", "YS TECH USA")]
    monkeypatch.setattr(company_names, "_SCOPED_RULES", rows)
    with pytest.raises(ValueError, match="leads to another row"):
        _employers_after_names([("a", "YS YECH"), ("a", "YS TECH")])


def test_an_apart_row_joins_nothing():
    from fec.cleaning.work.company_names import APART_FOR_EVERYONE, reviewed_employer_name

    # COMPASS and COMPASS INC are kept apart by a reviewed row (data/rules/employer_name_rules.csv).
    assert frozenset(("COMPASS", "COMPASS INC")) in APART_FOR_EVERYONE
    assert reviewed_employer_name("Compass, Inc.") == "COMPASS INC"
    assert reviewed_employer_name("COMPASS") == "COMPASS"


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
    resolve_employers(df)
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


def test_occupation_corrections_are_one_table():
    from fec.vocabulary.work_words import OCCUPATION_CORRECTIONS, TEXT_CORRECTIONS

    # No correction leads to another listed form: a filed value is corrected in one step.
    assert not [
        k for k, v in OCCUPATION_CORRECTIONS.items() if v in OCCUPATION_CORRECTIONS and OCCUPATION_CORRECTIONS[v] != v
    ]
    assert OCCUPATION_CORRECTIONS["ATTY"] == "ATTORNEY" and "ATTY" in TEXT_CORRECTIONS
    assert OCCUPATION_CORRECTIONS["XXX"] is None and "XXX" not in TEXT_CORRECTIONS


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
    from fec.cleaning import filing_corrections

    rows = filing_corrections._read_reviewed_filings()
    named = rows.index[rows["contributor_employer"].ne("") & rows["contributor_employer"].str.upper().ne("[CLEAR]")][0]
    cleared = rows.index[rows["contributor_employer"].str.upper().eq(filing_corrections.CLEAR)][0]
    df = pd.DataFrame({"sub_id": [named, cleared, "1"], "contributor_employer": ["FILED", "FILED", "FILED"]})
    for column in rows.columns.drop("contributor_employer"):
        df[column] = "FILED"
    filing_corrections.apply_filing_corrections(df)
    assert df["contributor_employer"][0] == rows.at[named, "contributor_employer"]
    assert pd.isna(df["contributor_employer"][1])
    assert df["contributor_employer"][2] == "FILED"


def _previous_employers_of(filings, tmp_path, monkeypatch, reviewed_rows="", row_order=None):
    """Run previous_employers on filings of (donor, date, status, employer, own company, identity)."""
    from fec.cleaning.work import previous_employer

    reviewed = tmp_path / "previous_employers.csv"
    reviewed.write_text("sub_id,name,previous_employer,source,note\n" + reviewed_rows, encoding="utf-8")
    monkeypatch.setattr(previous_employer, "PREVIOUS_EMPLOYERS_CSV", reviewed)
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
    return previous_employer.previous_employers(df, status)


def test_previous_employer_comes_from_an_earlier_filing_never_a_later_one(tmp_path, monkeypatch):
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
    found = _previous_employers_of(filings, tmp_path, monkeypatch)
    assert found[1] == "MAGIC"
    assert found[3] == "MAGIC"  # a NOT EMPLOYED filing between passes it on
    assert found[4] == ""
    assert found[6] == "ACME"
    assert (found[[0, 2, 5]] == "").all()  # only retired filings carry one


def test_a_retired_filing_keeps_the_company_it_names_when_the_donor_works_later(tmp_path, monkeypatch):
    filings = [
        ("shamah", "2023-05-22", "active", "OLD FIRM", "", "confirmed"),
        ("shamah", "2024-02-13", "retired", "RETIRED", "FIT FOR LIFE", "confirmed"),
        ("shamah", "2024-03-08", "retired", "RETIRED", "", "confirmed"),
        ("shamah", "2024-10-22", "active", "NEW FIRM", "", "confirmed"),
    ]
    found = _previous_employers_of(filings, tmp_path, monkeypatch)
    assert found[1] == "FIT FOR LIFE"  # its own company comes before the earlier job
    assert found[2] == "FIT FOR LIFE"  # an earlier retired filing's own company is carried on


def test_a_reviewed_previous_employer_wins_on_every_retired_filing(tmp_path, monkeypatch):
    filings = [
        ("storch", "2022-06-23", "retired", "RETIRED", "", "confirmed"),
        ("storch", "2022-09-16", "active", "ARISE", "", "confirmed"),
        ("storch", "2024-03-05", "retired", "RETIRED", "NAMED HERE", "confirmed"),
        ("cleared", "2022-01-01", "active", "TIGER", "", "confirmed"),
        ("cleared", "2023-01-01", "retired", "RETIRED", "", "confirmed"),
    ]
    rows = "1002,STORCH,ARISE CAPITAL PARTNERS,test,\n1004,CLEARED,[CLEAR],test,\n"
    found = _previous_employers_of(filings, tmp_path, monkeypatch, rows)
    assert found[0] == "ARISE CAPITAL PARTNERS"
    assert found[2] == "ARISE CAPITAL PARTNERS"
    assert found[4] == ""


def test_a_held_donor_keeps_only_what_its_own_filing_names(tmp_path, monkeypatch):
    filings = [
        ("meyers", "2022-01-01", "active", "ACME", "", "held"),
        ("meyers", "2023-01-01", "retired", "RETIRED", "", "held"),
        ("meyers", "2024-01-01", "retired", "RETIRED", "OWN FIRM", "held"),
    ]
    found = _previous_employers_of(filings, tmp_path, monkeypatch)
    assert found[1] == ""
    assert found[2] == "OWN FIRM"


def test_two_filings_on_one_day_give_the_same_answer_in_any_row_order(tmp_path, monkeypatch):
    filings = [
        ("calmas", "2026-08-08", "active", "NPS RENT ASSURANCE", "", "confirmed"),
        ("calmas", "2026-09-08", "active", "OTHER FIRM", "", "confirmed"),
        ("calmas", "2026-09-08", "retired", "RETIRED", "", "confirmed"),
    ]
    found = _previous_employers_of(filings, tmp_path, monkeypatch)
    reordered = _previous_employers_of(filings, tmp_path, monkeypatch, row_order=[2, 1, 0])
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
