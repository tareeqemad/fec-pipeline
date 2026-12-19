"""Ask Claude a category for new occupations, write rows."""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterator
from datetime import date

import anthropic

from fec import common, paths, rules

logger = common.get_logger(__name__)

SONNET = "claude-sonnet-5-5"
UNSURE = "UNSURE"
TEXTS_PER_REQUEST = 120
MAX_ANSWER_TOKENS = 16000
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
    common.read_env_file()
    with common.stop_on_value_error(logger):
        table = rules.read_rule_rows(paths.OCCUPATIONS)
    texts = sorted({common.uppercase_text(text) for text in trial}) if trial else read_new_occupations(table)
    if not texts:
        logger.info("No new occupations: nothing to ask.")
        return
    logger.info("Asking Claude about %s occupations", len(texts))
    categories = read_person_categories()
    request = build_request(categories, read_reviewed_examples(table, categories))
    client = anthropic.Anthropic(api_key=common.get_env("ANTHROPIC_API_KEY", required=True))
    source = f"{SOURCE_MARK} {date.today().isoformat()}: {SONNET}; not read by the owner"
    answers = {}
    try:
        for batch_answers in ask_claude(client, texts, request):
            answers |= batch_answers
            if not trial:
                append_table_rows(batch_answers, source)
    except anthropic.APIError as error:
        logger.error("The Claude API refused the request: %s", error)
        raise SystemExit(1) from error
    for text in texts:
        logger.info("  %-40s %s", text[:40], answers.get(text, "no row: unsure or no answer"))
    if trial:
        return
    logger.info(
        "Added %s rows to %s; %s texts got none", len(answers), paths.OCCUPATIONS.name, len(texts) - len(answers)
    )
    logger.info("Next: python clean.py")


def read_new_occupations(table: list[dict]) -> list[str]:
    """Return listed occupations the table still lacks."""
    if not paths.NEW_OCCUPATIONS_REPORT.exists():
        logger.error("%s is missing: run python clean.py first.", paths.NEW_OCCUPATIONS_REPORT)
        raise SystemExit(1)
    listed = common.read_rows(paths.NEW_OCCUPATIONS_REPORT)
    in_table = {row["text"] for row in table}
    new = {row["contributor_occupation"] for row in listed} - in_table - {""}
    read_otherwise = {row["contributor_occupation"] for row in listed if row["read_otherwise"] == "True"}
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


def ask_claude(client: anthropic.Anthropic, texts: list[str], request: dict) -> Iterator[dict[str, str]]:
    """Yield the categories the model gave each batch."""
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
            logger.warning("  %s gave no answer for %s texts (%s)", SONNET, len(batch), message.stop_reason)
            continue
        try:
            yield _read_batch_answers(message, batch)
        except (KeyError, TypeError, ValueError) as error:
            logger.warning("  %s gave an answer that is not the asked format: %s", SONNET, error)


def _read_batch_answers(message: anthropic.types.Message, batch: list[str]) -> dict[str, str]:
    """Return the categories one answer gives its batch."""
    text = next((block.text for block in message.content if block.type == "text"), "")
    return {
        batch[answer["id"]]: answer["category"]
        for answer in json.loads(text)["answers"]
        if 0 <= answer["id"] < len(batch) and answer["category"] != UNSURE
    }


def append_table_rows(answers: dict[str, str], source: str) -> None:
    """Append one row per answered text to occupations.csv."""
    columns = list(rules.RULE_FILES[paths.OCCUPATIONS.name][0])
    added = [
        dict.fromkeys(columns, "") | {"text": text, "category": category, "source": source}
        for text, category in answers.items()
    ]
    common.write_rows_atomic(paths.OCCUPATIONS, columns, common.read_rows(paths.OCCUPATIONS) + added)
