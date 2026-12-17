"""Propose occupation categories for human review."""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

import anthropic

from fec import common, paths, publication, rules
from fec.clean import work

logger = common.get_logger(__name__)

SONNET = "claude-sonnet-5-5"
UNSURE = "UNSURE"
TEXTS_PER_REQUEST = 120
MAX_ANSWER_TOKENS = 16000
SOURCE_MARK = work.PROPOSAL_SOURCE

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
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--try", dest="texts", nargs="+", help="show the answers for these texts; write nothing")
    modes.add_argument("--evaluate", type=Path, help="compare saved proposals against later human reviews offline")
    args = parser.parse_args()
    trial = args.texts
    try:
        publication.require_complete()
        table = rules.read_rule_rows(paths.OCCUPATIONS)
        table = [row for row in table if not row["source"].startswith(SOURCE_MARK)]
        if args.evaluate:
            evaluate(args.evaluate, table)
            return
    except (OSError, ValueError) as error:
        logger.error("%s", error)
        raise SystemExit(1) from error
    texts = sorted({common.uppercase_text(text) for text in trial}) if trial else read_new_occupations(table)
    if not texts:
        logger.info("No new occupations: nothing to ask.")
        return
    logger.info("Asking Claude about %s occupations", len(texts))
    categories = read_person_categories()
    request = build_request(categories, read_reviewed_examples(table, categories))
    common.load_env()
    client = anthropic.Anthropic(api_key=common.get_env("ANTHROPIC_API_KEY", required=True))
    try:
        answers = ask_claude(client, texts, request)
    except anthropic.APIError as error:
        logger.error("The Claude API refused the request: %s", error)
        raise SystemExit(1) from error
    except (KeyError, TypeError, ValueError) as error:
        logger.error("%s gave an answer that is not the asked format: %s", SONNET, error)
        raise SystemExit(1) from error
    for text in texts:
        logger.info("  %-40s %s", text[:40], answers[text])
    if trial:
        return
    write_proposals(answers)


def write_proposals(answers: dict[str, str]) -> None:
    """Save suggestions separately from every active rule."""
    path = paths.REPORTS_DIR / "occupation_proposals.csv"
    source = f"{SOURCE_MARK} {date.today().isoformat()}: {SONNET}; pending human review"
    rows = [{"text": text, "category": category, "source": source} for text, category in answers.items()]
    path.parent.mkdir(parents=True, exist_ok=True)
    common.write_rows_atomic(path, ["text", "category", "source"], rows)
    logger.info("Review %s before adding any approved categories to occupations.csv", path)


def evaluate(path: Path, table: list[dict]) -> None:
    """Compare archived predictions to subsequently reviewed categories."""
    reviewed = {row["text"]: row["category"] for row in table if row["category"]}
    allowed = {name for name, _ in read_person_categories()} | {UNSURE}
    predictions = {}
    for row in common.read_rows(path):
        text = row.get("text")
        if not text or text in predictions or row.get("category") not in allowed:
            raise ValueError(f"Invalid or duplicate proposal for {text!r}")
        predictions[text] = row["category"]
    overlap = predictions.keys() & reviewed.keys()
    answered = [text for text in overlap if predictions[text] != UNSURE]
    correct = sum(predictions[text] == reviewed[text] for text in answered)
    logger.info(
        "Total %d, reviewed %d, answered among reviewed %d, correct %d",
        len(predictions),
        len(overlap),
        len(answered),
        correct,
    )


def read_new_occupations(table: list[dict]) -> list[str]:
    """Return listed occupations the table still lacks."""
    if not paths.NEW_OCCUPATIONS_REPORT.exists():
        logger.error("%s is missing: run python clean.py first.", paths.NEW_OCCUPATIONS_REPORT)
        raise SystemExit(1)
    listed = common.read_rows(paths.NEW_OCCUPATIONS_REPORT)
    in_table = {row["text"] for row in table}
    new = {row["contributor_occupation"] for row in listed} - in_table - {""}
    read_otherwise = {row["contributor_occupation"] for row in listed if row["read_otherwise"] != "False"}
    for text in sorted(new & read_otherwise):
        logger.info("  %-40s no row: a row would read it otherwise; a person reads it", text[:40])
    return sorted(new - read_otherwise)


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


def read_reviewed_examples(table: list[dict], categories: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Return reviewed rows shown to the model as examples."""
    offered = {name for name, _ in categories}
    return sorted(
        (row["text"], row["category"])
        for row in table
        if row["category"] in offered and not row["source"].startswith(SOURCE_MARK)
    )


def ask_claude(client: anthropic.Anthropic, texts: list[str], request: dict) -> dict[str, str]:
    """Return the category the model gave each text."""
    allowed = {name for name, _ in read_person_categories()} | {UNSURE}
    answers = {}
    for start in range(0, len(texts), TEXTS_PER_REQUEST):
        batch = texts[start : start + TEXTS_PER_REQUEST]
        listed = "\n".join(f"{number}. {text}" for number, text in enumerate(batch))
        message = client.messages.create(
            model=SONNET,
            max_tokens=MAX_ANSWER_TOKENS,
            system=request["system"],
            output_config={"effort": "low", "format": request["format"]},
            messages=[{"role": "user", "content": "Categorize each occupation by its number:\n" + listed}],
        )
        if message.stop_reason != "end_turn":
            raise ValueError(f"Batch stopped with {message.stop_reason}")
        text = next((block.text for block in message.content if block.type == "text"), "")
        answers.update(validate_batch(json.loads(text), batch, allowed))
    return answers


def validate_batch(payload: dict, batch: list[str], allowed: set[str]) -> dict[str, str]:
    """Require one valid response per requested occupation."""
    if not isinstance(payload, dict) or not isinstance(payload.get("answers"), list):
        raise ValueError("Expected an answers array")
    answers = {}
    for row in payload["answers"]:
        if not isinstance(row, dict) or set(row) != {"id", "category"}:
            raise ValueError("Invalid answer fields")
        index = row["id"]
        if type(index) is not int or not 0 <= index < len(batch) or index in answers:
            raise ValueError(f"Invalid or duplicate answer ID {index!r}")
        if row["category"] not in allowed:
            raise ValueError(f"Invalid category for ID {index}")
        answers[index] = row["category"]
    if len(answers) != len(batch):
        raise ValueError("Missing answers")
    return {text: answers[index] for index, text in enumerate(batch)}
