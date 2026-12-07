"""The review app: one page that shows what the last clean.py run left to decide, and saves each decision.

Run: python review.py     then open http://127.0.0.1:8000

Routes, in the order a review uses them:
    GET  /                              the page (fec/review/static)
    GET  /api/summary                   how much waits in each list, the quality checks, the unsaved rule files
    GET  /api/categories                the occupation categories to choose from
    GET  /api/occupations               occupations without a category
    POST /api/occupations               save one category            -> data/rules/occupation_categories.csv
    GET  /api/employer-spellings        company names that may be one company, with who files each
    POST /api/employer-spellings/join   say they are one company     -> data/rules/employer_name_rules.csv
    POST /api/employer-spellings/apart  say they are different ones  -> data/rules/employer_names_kept_apart.csv
    GET  /api/held                      filings that count toward nobody (read only)
    GET  /health                        the app answers

A saved decision changes a rules file only. The cleaned data follows after clean.py, geocode.py and
resolve.py run again, and the decision is kept once the file is committed.
"""

from __future__ import annotations

import os
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from fec.common.settings import load_env
from fec.review import decisions, queues
from fec.vocabulary.work_words import VALID_CATEGORIES

STATIC_DIR = Path(__file__).parent / "static"

app = FastAPI(title="FEC review", docs_url="/api/docs", redoc_url=None)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class OccupationDecision(BaseModel):
    """The category a reviewer gives one occupation text."""

    occupation: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=100)
    source: str = Field(min_length=1, max_length=1000)


class JoinDecision(BaseModel):
    """Spellings a reviewer found to be one company, and the name that company keeps."""

    canonical: str = Field(min_length=1, max_length=200)
    variants: list[str] = Field(min_length=1, max_length=50)
    source: str = Field(min_length=1, max_length=1000)


class ApartDecision(BaseModel):
    """Names a reviewer found to be different companies."""

    maybe_one_company: str = Field(min_length=1, max_length=200)
    employers: list[str] = Field(min_length=2, max_length=50)
    source: str = Field(min_length=1, max_length=1000)


def _refuse(error: decisions.DecisionError) -> HTTPException:
    return HTTPException(status_code=422, detail=str(error))


@app.get("/")
def show_page() -> FileResponse:
    """Serve the review page."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def check_health() -> dict:
    """Say that the app answers."""
    return {"status": "ok"}


@app.get("/api/summary")
def summarize() -> dict:
    """Count what waits in each list and report the last run's checks and the unsaved rule files."""
    held = queues.read_held_filings()
    return {
        "occupations": len(queues.read_new_occupations()),
        "employer_spellings": len(queues.read_employer_spelling_groups()),
        "held_names": len(held),
        "held_filings": sum(entry["filings"] for entry in held),
        "quality_checks": queues.read_quality_checks(),
        "unsaved_rule_files": queues.read_unsaved_rule_files(),
    }


@app.get("/api/categories")
def list_categories() -> list[str]:
    """List the occupation categories."""
    return sorted(VALID_CATEGORIES)


@app.get("/api/occupations")
def list_occupations() -> list[dict]:
    """List the occupations that have no category yet."""
    return queues.read_new_occupations()


@app.post("/api/occupations", status_code=201)
def decide_occupation(decision: OccupationDecision) -> dict:
    """Save the category of one occupation."""
    try:
        decisions.save_occupation_category(decision.occupation, decision.category, decision.source)
    except decisions.DecisionError as error:
        raise _refuse(error) from error
    return {"saved": decision.occupation}


@app.get("/api/employer-spellings")
def list_employer_spellings() -> list[dict]:
    """List the company names that may be one company."""
    return queues.read_employer_spelling_groups()


@app.post("/api/employer-spellings/join", status_code=201)
def decide_one_company(decision: JoinDecision) -> dict:
    """Save that several spellings are one company."""
    try:
        decisions.join_employer_spellings(decision.canonical, decision.variants, decision.source)
    except decisions.DecisionError as error:
        raise _refuse(error) from error
    return {"saved": decision.canonical}


@app.post("/api/employer-spellings/apart", status_code=201)
def decide_different_companies(decision: ApartDecision) -> dict:
    """Save that several names are different companies."""
    try:
        decisions.keep_employer_names_apart(decision.maybe_one_company, decision.employers, decision.source)
    except decisions.DecisionError as error:
        raise _refuse(error) from error
    return {"saved": decision.maybe_one_company}


@app.get("/api/held")
def list_held_filings() -> list[dict]:
    """List the filings that count toward nobody."""
    return queues.read_held_filings()


def main() -> None:
    """Start the app for the reviewer's own machine only."""
    load_env()
    # 127.0.0.1: the app writes rule files and has no login, so it must not be reachable from the network.
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("REVIEW_PORT", "8000")))
