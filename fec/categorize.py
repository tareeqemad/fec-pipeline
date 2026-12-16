"""Ask Claude a category for new occupations, write rows."""

from __future__ import annotations

import argparse
import csv
import json
from datetime import date

import anthropic
import pandas as pd

from fec.clean.work import STATUS_WORDS, tidy_box_text
from fec.common import (
    CLEANED_CSV,
    NEW_OCCUPATIONS_CSV,
    OCCUPATIONS_CSV,
    RAW_CSV,
    get_logger,
    load_env,
    read_pipeline_csv,
    read_rows,
    word_rows,
    words,
)
from fec.database.rosters import read_rosters
from fec.rules import apply_filing_corrections, build_filing_corrections, read_rule_rows

logger = get_logger(__name__)

SONNET = "claude-sonnet-5-5"
UNSURE = "UNSURE"
TEXTS_PER_REQUEST = 120
SOURCE_MARK = "categorize.py"

INSTRUCTIONS = """You assign a category to the occupation a political donor wrote on a US FEC filing.

Answer with one category from the list for each text, following the conventions the reviewed examples show.
Read only the text: do not guess a job or a field the text does not name. A rank or role without a field
(CEO, PRESIDENT, OWNER) follows the examples. Answer OTHER when the examples would: no category fits, or the
text names no job. Answer UNSURE when the text states a work status rather than a job (a person decides those),
or when you cannot tell which category the examples' conventions give.

Categories (a note follows some):
{categories}"""


def _table_rows() -> list[dict]:
    """Read the rows of occupations.csv."""
    return read_rule_rows(OCCUPATIONS_CSV.name, OCCUPATIONS_CSV.parent)


def read_new_occupations() -> list[str]:
    """Return listed occupations the table still lacks."""
    if not NEW_OCCUPATIONS_CSV.exists():
        raise SystemExit(f"{NEW_OCCUPATIONS_CSV} is missing: run python clean.py first.")
    listed = {row["contributor_occupation"] for row in read_rows(NEW_OCCUPATIONS_CSV)}
    in_table = {row["text"] for row in _table_rows()}
    read_otherwise = read_texts_read_otherwise()
    for text in sorted((listed - in_table) & read_otherwise):
        logger.info("  %-40s no row: a row would read it otherwise; a person reads it", text[:40])
    return sorted(listed - in_table - read_otherwise - {""})


def read_texts_read_otherwise() -> set[str]:
    """Read the files and return the texts read otherwise."""
    cleaned = read_pipeline_csv(CLEANED_CSV)
    corrections = build_filing_corrections(read_rule_rows("filing_corrections.csv"))
    roster_employers = read_rosters(set(cleaned["donor_key"]))["employer"]
    return texts_read_otherwise(read_pipeline_csv(RAW_CSV), cleaned, corrections, roster_employers)


def texts_read_otherwise(
    raw: pd.DataFrame, cleaned: pd.DataFrame, corrections: pd.DataFrame, roster_employers: pd.Series
) -> set[str]:
    """Return texts a category row would read otherwise."""
    filed = raw[["sub_id", "contributor_employer", "contributor_occupation"]].copy()
    apply_filing_corrections(filed, corrections)
    employer_boxes = pd.concat([filed["contributor_employer"], roster_employers])
    in_employer_box = set(employer_boxes.map(lambda text: tidy_box_text(text, employer=True)))
    occupation_box = filed["contributor_occupation"].map(lambda text: tidy_box_text(text, employer=False))
    shown = filed["sub_id"].map(cleaned.set_index("sub_id")["contributor_occupation"]).fillna("")
    shown_otherwise = set(occupation_box[occupation_box.ne(shown)])
    return (in_employer_box | shown_otherwise) - {""}


def read_person_categories() -> list[tuple[str, str]]:
    """Return the job categories the model may give."""
    left_out = words("categories_not_for_a_job") | STATUS_WORDS
    return [(row["word"], row["note"]) for row in word_rows("category_names") if row["word"] not in left_out]


def read_reviewed_examples(categories: set[str]) -> list[tuple[str, str]]:
    """Return reviewed rows shown to the model as examples."""
    return sorted(
        (row["text"], row["category"])
        for row in _table_rows()
        if row["category"] in categories and not row["source"].startswith(SOURCE_MARK)
    )


def build_request(categories: list[tuple[str, str]], examples: list[tuple[str, str]]) -> dict:
    """Return the system prompt and the answer format."""
    listed = "\n".join(f"- {name}" + (f": {note}" if note else "") for name, note in categories)
    shown = "\n".join(f"{text} => {category}" for text, category in examples)
    answer = {
        "type": "object",
        "properties": {
            "id": {"type": "integer"},
            "category": {"type": "string", "enum": [name for name, _ in categories] + [UNSURE]},
        },
        "required": ["id", "category"],
        "additionalProperties": False,
    }
    schema = {
        "type": "object",
        "properties": {"answers": {"type": "array", "items": answer}},
        "required": ["answers"],
        "additionalProperties": False,
    }
    system = [
        {"type": "text", "text": INSTRUCTIONS.format(categories=listed)},
        {"type": "text", "text": "Reviewed examples:\n" + shown, "cache_control": {"type": "ephemeral"}},
    ]
    return {"system": system, "format": {"type": "json_schema", "schema": schema}}


def ask_claude(client: anthropic.Anthropic, texts: list[str], request: dict, categories: set[str]) -> dict[str, str]:
    """Return the category the model gave each text."""
    answers = {}
    for start in range(0, len(texts), TEXTS_PER_REQUEST):
        batch = texts[start : start + TEXTS_PER_REQUEST]
        listed = "\n".join(f"{number}. {text}" for number, text in enumerate(batch))
        message = client.beta.messages.create(
            model=SONNET,
            max_tokens=16000,
            system=request["system"],
            output_config={"effort": "low", "format": request["format"]},
            messages=[{"role": "user", "content": "Categorize each occupation by its number:\n" + listed}],
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if message.stop_reason != "end_turn" or message.model != SONNET:
            logger.warning("  %s gave no answer for %s texts (%s)", SONNET, len(batch), message.stop_reason)
            continue
        text = next(block.text for block in message.content if block.type == "text")
        for answer in json.loads(text)["answers"]:
            if 0 <= answer["id"] < len(batch) and answer["category"] in categories:
                answers[batch[answer["id"]]] = answer["category"]
    return answers


def append_table_rows(answers: dict[str, str], source: str) -> None:
    """Append one row per answered text to occupations.csv."""
    line_end = "\r\n" if b"\r\n" in OCCUPATIONS_CSV.read_bytes() else "\n"
    with open(OCCUPATIONS_CSV, "a", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator=line_end)
        for text, category in answers.items():
            writer.writerow([text, "", "", category, source])


def main() -> None:
    """Categorize new occupations, or show answers for --try."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--try", dest="texts", nargs="+", help="show the answers for these texts; write nothing")
    trial = parser.parse_args().texts
    load_env()
    texts = sorted({" ".join(text.upper().split()) for text in trial}) if trial else read_new_occupations()
    if not texts:
        logger.info("No new occupations: nothing to ask.")
        return
    logger.info("Asking Claude about %s occupations", len(texts))
    categories = read_person_categories()
    offered = {name for name, _ in categories}
    request = build_request(categories, read_reviewed_examples(offered))
    answers = ask_claude(anthropic.Anthropic(), texts, request, offered)
    for text in texts:
        logger.info("  %-40s %s", text[:40], answers.get(text, "no row: unsure or no answer"))
    if trial:
        return
    append_table_rows(answers, f"{SOURCE_MARK} {date.today().isoformat()}: {SONNET}; not read by the owner")
    logger.info("Added %s rows to %s; %s texts got none", len(answers), OCCUPATIONS_CSV.name, len(texts) - len(answers))
    logger.info("Next: python clean.py")
