"""Ask Claude a category for new occupations, write rows."""

from __future__ import annotations

import argparse
import csv
import json
from datetime import date

import anthropic
import pandas as pd

from fec import common, paths, rules
from fec.clean import work

logger = common.get_logger(__name__)

SONNET = "claude-sonnet-5-5"
UNSURE = "UNSURE"
TEXTS_PER_REQUEST = 120
MAX_ANSWER_TOKENS = 16000
API_BETAS = ["server-side-fallback-2026-07-01"]
SOURCE_MARK = "categorize.py"

INSTRUCTIONS = """You assign a category to the occupation a political donor wrote on a US FEC filing.

Answer with one category from the list for each text, following the conventions the reviewed examples show.
Read only the text: do not guess a job or a field the text does not name. A rank or role without a field
(CEO, PRESIDENT, OWNER) follows the examples. Answer OTHER when the examples would: no category fits, or the
text names no job. Answer UNSURE when the text states a work status rather than a job (a person decides those),
or when you cannot tell which category the examples' conventions give.

Categories (a note follows some):
{categories}"""


def main() -> None:
    """Categorize new occupations, or show answers for --try."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--try", dest="texts", nargs="+", help="show the answers for these texts; write nothing")
    trial = parser.parse_args().texts
    common.load_env()
    try:
        table = read_table()
    except ValueError as error:
        logger.error("%s", error)
        raise SystemExit(1) from error
    texts = sorted({common.uppercase_text(text) for text in trial}) if trial else read_new_occupations(table)
    if not texts:
        logger.info("No new occupations: nothing to ask.")
        return
    logger.info("Asking Claude about %s occupations", len(texts))
    categories = read_person_categories()
    offered = {name for name, _ in categories}
    request = build_request(categories, read_reviewed_examples(table, offered))
    answers = ask_claude(anthropic.Anthropic(), texts, request, offered)
    for text in texts:
        logger.info("  %-40s %s", text[:40], answers.get(text, "no row: unsure or no answer"))
    if trial:
        return
    append_table_rows(answers, f"{SOURCE_MARK} {date.today().isoformat()}: {SONNET}; not read by the owner")
    logger.info(
        "Added %s rows to %s; %s texts got none", len(answers), paths.OCCUPATIONS.name, len(texts) - len(answers)
    )
    logger.info("Next: python clean.py")


def read_table() -> list[dict]:
    """Read the rows of occupations.csv."""
    return rules.read_rule_rows(paths.OCCUPATIONS.name, paths.OCCUPATIONS.parent)


def read_new_occupations(table: list[dict]) -> list[str]:
    """Return listed occupations the table still lacks."""
    if not paths.NEW_OCCUPATIONS_REPORT.exists():
        logger.error("%s is missing: run python clean.py first.", paths.NEW_OCCUPATIONS_REPORT)
        raise SystemExit(1)
    listed = {row["contributor_occupation"] for row in common.read_rows(paths.NEW_OCCUPATIONS_REPORT)}
    in_table = {row["text"] for row in table}
    read_otherwise = read_texts_read_otherwise()
    for text in sorted((listed - in_table) & read_otherwise):
        logger.info("  %-40s no row: a row would read it otherwise; a person reads it", text[:40])
    return sorted(listed - in_table - read_otherwise - {""})


def read_texts_read_otherwise() -> set[str]:
    """Read the files and return the texts read otherwise."""
    cleaned = common.read_pipeline_csv(paths.CLEANED_FILINGS)
    corrections = rules.build_filing_corrections(rules.read_rule_rows("filing_corrections.csv"))
    return find_texts_read_otherwise(common.read_pipeline_csv(paths.RAW_FILINGS), cleaned, corrections)


def find_texts_read_otherwise(raw: pd.DataFrame, cleaned: pd.DataFrame, corrections: pd.DataFrame) -> set[str]:
    """Return texts a category row would read otherwise."""
    filed = raw[["sub_id", "contributor_employer", "contributor_occupation"]]
    rules.apply_filing_corrections(filed, corrections)
    in_employer_box = set(filed["contributor_employer"].map(lambda text: work.tidy_box_text(text, employer=True)))
    occupation_box = filed["contributor_occupation"].map(lambda text: work.tidy_box_text(text, employer=False))
    shown = filed["sub_id"].map(cleaned.set_index("sub_id")["contributor_occupation"]).fillna("")
    shown_otherwise = set(occupation_box[occupation_box.ne(shown)])
    return (in_employer_box | shown_otherwise) - {""}


def read_person_categories() -> list[tuple[str, str]]:
    """Return the job categories the model may give."""
    left_out = common.get_words("categories_not_for_a_job") | common.STATUS_WORDS
    return [(row["word"], row["note"]) for row in common.get_word_rows("category_names") if row["word"] not in left_out]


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


def read_reviewed_examples(table: list[dict], categories: set[str]) -> list[tuple[str, str]]:
    """Return reviewed rows shown to the model as examples."""
    return sorted(
        (row["text"], row["category"])
        for row in table
        if row["category"] in categories and not row["source"].startswith(SOURCE_MARK)
    )


def ask_claude(client: anthropic.Anthropic, texts: list[str], request: dict, categories: set[str]) -> dict[str, str]:
    """Return the category the model gave each text."""
    answers = {}
    for start in range(0, len(texts), TEXTS_PER_REQUEST):
        batch = texts[start : start + TEXTS_PER_REQUEST]
        listed = "\n".join(f"{number}. {text}" for number, text in enumerate(batch))
        message = client.beta.messages.create(
            model=SONNET,
            max_tokens=MAX_ANSWER_TOKENS,
            system=request["system"],
            output_config={"effort": "low", "format": request["format"]},
            messages=[{"role": "user", "content": "Categorize each occupation by its number:\n" + listed}],
            betas=API_BETAS,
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
    line_end = "\r\n" if b"\r\n" in paths.OCCUPATIONS.read_bytes() else "\n"
    with open(paths.OCCUPATIONS, "a", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator=line_end)
        for text, category in answers.items():
            writer.writerow([text, "", "", category, source])
