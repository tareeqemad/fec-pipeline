"""Tests of the review app: what waits for a decision, and how a decision is saved."""

import csv

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from fec.cleaning.work import company_names
from fec.common import settings
from fec.review import pipeline, queues

SOURCE = "the same family in the same town files both names"


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Point the app at small files of its own, so no test touches the project's rules."""
    rules, reports = tmp_path / "rules", tmp_path / "reports"
    rules.mkdir()
    reports.mkdir()
    files = {
        rules / "occupation_categories.csv": "occupation,category,source\nATTORNEY,LEGAL,read by hand\n",
        rules / "employer_name_rules.csv": "variant,canonical,source,action,anchor_sub_id\n",
        rules / "employer_names_kept_apart.csv": "maybe_one_company,employer,source\n",
        rules / "donor_identity_rules.csv": 'action,name_a,note,evidence\nhold,"DOE, JANE JOHN",names two people,\n',
        reports / "new_occupations.csv": "contributor_occupation,occupation_category,rows\n"
        "QUANTUM TOPOLOGIST,OTHER,3\nATTORNEY,LEGAL,9\n",
        reports / "employer_spellings.csv": "maybe_one_company,employer,filings,donors,apart_by\n"
        "ACME,ACME,4,1,legal form or THE\nACME,ACME LLC,2,1,legal form or THE\n",
    }
    for path, text in files.items():
        path.write_text(text, encoding="utf-8")
    cleaned = tmp_path / "contributions_cleaned.csv"
    pd.DataFrame(
        {
            "sub_id": ["1", "2", "3"],
            "entity_type": "INDIVIDUAL",
            "identity_status": ["confirmed", "confirmed", "held"],
            "contributor_name": ["ROE, RICHARD", "ROE, RUTH", "DOE, JANE JOHN"],
            "contributor_city": "AUSTIN",
            "contributor_state": "TX",
            "contributor_employer": ["ACME", "ACME LLC", "RETIRED"],
            "contributor_occupation": ["OWNER", "OWNER", "RETIRED"],
            "contribution_receipt_date": ["2026-01-05", "2026-02-05", "2026-03-05"],
            "contribution_receipt_amount": ["100", "200", "250.50"],
        }
    ).to_csv(cleaned, index=False)

    monkeypatch.setattr(settings, "RULES_DIR", rules)
    monkeypatch.setattr(settings, "REPORTS_DIR", reports)
    monkeypatch.setattr(settings, "CLEANED_CSV", cleaned)
    monkeypatch.setattr(settings, "OCCUPATION_CATEGORIES_CSV", rules / "occupation_categories.csv")
    monkeypatch.setattr(settings, "EMPLOYER_NAME_RULES_CSV", rules / "employer_name_rules.csv")
    monkeypatch.setattr(settings, "EMPLOYER_NAMES_KEPT_APART_CSV", rules / "employer_names_kept_apart.csv")
    monkeypatch.setattr(company_names, "EMPLOYER_NAME_RULES_CSV", rules / "employer_name_rules.csv")
    monkeypatch.setattr(queues, "read_unsaved_rule_files", list)
    return TestClient(pipeline.app)


def read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_the_page_and_the_summary_answer(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert "مراجعة التنظيف" in client.get("/").text
    summary = client.get("/api/summary").json()
    assert (summary["occupations"], summary["employer_spellings"]) == (1, 1)
    assert (summary["held_names"], summary["held_filings"]) == (1, 1)
    assert summary["quality_checks"]["passed"] is None  # no run yet in these files


def test_an_occupation_waits_until_it_has_a_category(client):
    waiting = client.get("/api/occupations").json()
    assert [item["occupation"] for item in waiting] == ["QUANTUM TOPOLOGIST"]  # ATTORNEY is listed already

    decision = {"occupation": "quantum topologist", "category": "SCIENCE / RESEARCH", "source": "a research post"}
    assert client.post("/api/occupations", json=decision).status_code == 201
    saved = read(settings.OCCUPATION_CATEGORIES_CSV)[-1]
    assert (saved["occupation"], saved["category"]) == ("QUANTUM TOPOLOGIST", "SCIENCE / RESEARCH")
    assert saved["source"].startswith("reviewed ") and saved["source"].endswith(": a research post")
    assert client.get("/api/occupations").json() == []
    assert client.post("/api/occupations", json=decision).status_code == 422  # decided once


def test_a_decision_without_a_source_or_with_an_unknown_category_is_refused(client):
    no_source = {"occupation": "QUANTUM TOPOLOGIST", "category": "SCIENCE / RESEARCH", "source": "ok"}
    answer = client.post("/api/occupations", json=no_source)
    assert answer.status_code == 422 and "source" in answer.json()["detail"]
    unknown = {"occupation": "QUANTUM TOPOLOGIST", "category": "WIZARDRY", "source": "a research post"}
    assert client.post("/api/occupations", json=unknown).status_code == 422
    assert len(read(settings.OCCUPATION_CATEGORIES_CSV)) == 1  # nothing was written


def test_company_names_show_who_files_them_and_can_be_joined(client):
    (group,) = client.get("/api/employer-spellings").json()
    assert [name["employer"] for name in group["names"]] == ["ACME", "ACME LLC"]
    assert group["names"][1]["filers"][0]["contributor_name"] == "ROE, RUTH"

    decision = {"canonical": "ACME LLC", "variants": ["ACME", "ACME LLC"], "source": SOURCE}
    assert client.post("/api/employer-spellings/join", json=decision).status_code == 201
    (row,) = read(settings.EMPLOYER_NAME_RULES_CSV)
    assert (row["variant"], row["canonical"], row["action"], row["anchor_sub_id"]) == (
        "ACME",
        "ACME LLC",
        "spelling",
        "",
    )
    assert client.get("/api/employer-spellings").json() == []
    assert client.post("/api/employer-spellings/join", json=decision).status_code == 422  # decided once


def test_company_names_can_be_kept_apart(client):
    decision = {"maybe_one_company": "ACME", "employers": ["ACME", "ACME LLC"], "source": "two firms in two states"}
    assert client.post("/api/employer-spellings/apart", json=decision).status_code == 201
    assert [row["employer"] for row in read(settings.EMPLOYER_NAMES_KEPT_APART_CSV)] == ["ACME", "ACME LLC"]
    assert read(settings.EMPLOYER_NAME_RULES_CSV) == []
    assert client.get("/api/employer-spellings").json() == []


def test_held_filings_are_listed_with_their_reason(client):
    (entry,) = client.get("/api/held").json()
    assert (entry["name"], entry["filings"], entry["total"]) == ("DOE, JANE JOHN", 1, 250.5)
    assert entry["reason"] == "names two people"
