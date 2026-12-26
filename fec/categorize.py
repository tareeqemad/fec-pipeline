"""Ask Claude a category for new occupations, write rows."""

import argparse
import json
import logging
import time
from collections import Counter
from collections.abc import Iterator
from datetime import date

import anthropic

from fec.shared import files, paths, rules, runs, text_tools, word_lists

logger = logging.getLogger(__name__)

_SONNET = "claude-sonnet-5-5"
_UNSURE = "UNSURE"
_TEXTS_PER_REQUEST = 120
_MAX_ANSWER_TOKENS = 16000
_SOURCE_MARK = "categorize.py"

_INSTRUCTIONS = """You assign a category to the occupation a political donor wrote on a US FEC filing.

Answer with one category from the list for each text, following the conventions the reviewed examples show.
Read only the text: do not guess a job or a field the text does not name. A rank or role without a field
(CEO, PRESIDENT, OWNER) follows the examples. Answer OTHER when the examples would: no category fits, or the
text names no job. Answer UNSURE when the text states a work status rather than a job (a person decides those),
or when you cannot tell which category the examples' conventions give.

Categories (a note follows some):
{categories}"""


# Categorize new occupations, or show answers for --try.
def main() -> None:
    runs.set_up_logging()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--try", dest="texts", nargs="+", help="show the answers for these texts; write nothing")
    args = parser.parse_args()
    start = time.perf_counter()
    runs.read_env_file()
    with runs.stop_on(ValueError):
        rows_added = _categorize(args.texts)
    if rows_added:
        logger.info("Completed in %s. Next: python clean.py", runs.get_elapsed_text(start))


# Ask about --try or new texts; return the rows added.
def _categorize(trial: list[str] | None) -> int:
    table = rules.read_rule_rows(paths.OCCUPATIONS)
    texts = sorted({text_tools.uppercase_text(text) for text in trial}) if trial else _read_new_occupations(table)
    if not texts:
        logger.info("No new occupations: nothing to ask")
        return 0
    logger.info("Asking Claude about %s occupations", len(texts))
    categories = _read_job_categories()
    request = _build_request(categories, _read_reviewed_examples(table, categories))
    client = anthropic.Anthropic(api_key=runs.get_env("ANTHROPIC_API_KEY", required=True))
    source = f"{_SOURCE_MARK} {date.today().isoformat()}; not read by the owner"
    answers = {}
    for batch_answers in _ask_claude(client, texts, request):
        answers |= batch_answers
        if not trial:
            _append_table_rows(batch_answers, source)
    for text in texts:
        logger.info("  %-40s %s", text[:40], answers.get(text, "no row: unsure or no answer"))
    if trial:
        return 0
    logger.info("Rows added: %s | texts without one: %s", len(answers), len(texts) - len(answers))
    return len(answers)


# Return listed occupations the table still lacks.
def _read_new_occupations(table: list[dict]) -> list[str]:
    runs.check_file(paths.NEW_OCCUPATIONS_REPORT, written_by="clean.py")
    listed = files.read_rows(paths.NEW_OCCUPATIONS_REPORT)
    in_table = {row["text"] for row in table}
    new = {row["contributor_occupation"] for row in listed} - in_table - {""}
    read_otherwise = {row["contributor_occupation"] for row in listed if row["read_otherwise"] == "True"}
    for text in sorted(new & read_otherwise):
        logger.info("  %-40s no row: a row would read it otherwise; a person reads it", text[:40])
    return sorted(new - read_otherwise)


# Return the job categories the model may give.
def _read_job_categories() -> list[tuple[str, str]]:
    left_out = word_lists.STATUS_WORDS | {"NO OCCUPATION"}
    return [
        (row["word"], row["note"]) for row in word_lists.get_word_rows("category_names") if row["word"] not in left_out
    ]


# Return the system prompt and the answer format.
def _build_request(categories: list[tuple[str, str]], examples: list[tuple[str, str]]) -> dict:
    listed = "\n".join(f"- {name}" + (f": {note}" if note else "") for name, note in categories)
    shown = "\n".join(f"{text} => {category}" for text, category in examples)
    answer = {
        "type": "object",
        "properties": {
            "id": {"type": "integer"},
            "category": {"type": "string", "enum": [name for name, _ in categories] + [_UNSURE]},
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
        {"type": "text", "text": _INSTRUCTIONS.format(categories=listed)},
        {"type": "text", "text": "Reviewed examples:\n" + shown, "cache_control": {"type": "ephemeral"}},
    ]
    return {"system": system, "format": {"type": "json_schema", "schema": schema}}


# Return reviewed rows shown to the model as examples.
def _read_reviewed_examples(table: list[dict], categories: list[tuple[str, str]]) -> list[tuple[str, str]]:
    offered = {name for name, _ in categories}
    return sorted(
        (row["text"], row["category"])
        for row in table
        if row["category"] in offered and not row["source"].startswith(_SOURCE_MARK)
    )


# Yield the categories the model gave each batch.
def _ask_claude(client: anthropic.Anthropic, texts: list[str], request: dict) -> Iterator[dict[str, str]]:
    for start in range(0, len(texts), _TEXTS_PER_REQUEST):
        batch = texts[start : start + _TEXTS_PER_REQUEST]
        listed = "\n".join(f"{number}. {text}" for number, text in enumerate(batch))
        try:
            message = client.messages.create(
                model=_SONNET,
                max_tokens=_MAX_ANSWER_TOKENS,
                system=request["system"],
                output_config={"effort": "low", "format": request["format"]},
                messages=[{"role": "user", "content": "Categorize each occupation by its number:\n" + listed}],
            )
        except anthropic.APIError as error:
            raise ValueError(f"The Claude API refused the request: {error}") from error
        if message.stop_reason != "end_turn":
            logger.warning("%s gave no answer for %s texts (%s)", _SONNET, len(batch), message.stop_reason)
            continue
        try:
            yield read_batch_answers(message, batch)
        except (KeyError, TypeError, ValueError) as error:
            logger.warning("%s gave an answer that is not the asked format: %s", _SONNET, error)


# Return the one category given each text of a batch.
def read_batch_answers(message: anthropic.types.Message, batch: list[str]) -> dict[str, str]:
    text = next((block.text for block in message.content if block.type == "text"), "")
    answers = dict.fromkeys((answer["id"], answer["category"]) for answer in json.loads(text)["answers"])
    times = Counter(number for number, _ in answers)
    return {
        batch[number]: category
        for number, category in answers
        if 0 <= number < len(batch) and times[number] == 1 and category != _UNSURE
    }


# Append one row per answered text to occupations.csv.
def _append_table_rows(answers: dict[str, str], source: str) -> None:
    columns = list(rules.RULE_FILES[paths.OCCUPATIONS.name][0])
    added = [{"text": text, "category": category, "source": source} for text, category in answers.items()]
    files.write_rows_atomic(paths.OCCUPATIONS, columns, files.read_rows(paths.OCCUPATIONS) + added)
