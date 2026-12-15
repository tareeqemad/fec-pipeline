"""Give each new occupation a category with Claude, and write it as a row of the reviewed table.

Run: python categorize.py              the occupations clean.py listed in data/reports/new_occupations.csv
     python categorize.py --try TEXT   what the models answer for these texts; nothing is written

clean.py never calls a model: it reads data/rules/occupation_categories.csv. This command adds rows to that
table, each with its source, and clean.py is then run again. The rows written by people stay as they are; only a
text the table lacks is asked, so a second run before clean.py writes no row twice. Each row's source says it is
proposed: a model wrote it and no person has read it yet.

Steps, in order (main):
    1. read_new_occupations     the texts clean.py found without a category, less those the table has now
    2. ask_claude, twice        Sonnet 5.5, with every reviewed row as an example, the examples in two orders
    3. find_doubtful            the two answers differ, one is UNSURE, or the word rule names another category
    4. ask_claude               Opus 5.5 reads only the doubtful texts
    5. settle_category          agreement stands; Opus stands when it agrees with an earlier answer; otherwise
                                the text is held: it gets no row and keeps the word rule's category in clean.py
    6. append_table_rows        data/rules/occupation_categories.csv (texts not held), and
                                data/reports/categorized_occupations.csv (every text, the held ones too)

Measured on 2026-12-13 against the 3,021 reviewed rows (half the table as examples for the other half): 92% of
the answers are the reviewed category, 21 texts held, $1.68 for all of them.
"""

from __future__ import annotations

import argparse
import csv
import json
from dataclasses import dataclass
from datetime import date

import anthropic
import pandas as pd

from fec.cleaning.work.occupation_categories import category_of_last_word, read_occupation_categories
from fec.common import settings as env
from fec.common.files import read_rows, write_csv_atomic
from fec.common.log import get_logger
from fec.common.settings import CATEGORIZED_OCCUPATIONS_CSV, NEW_OCCUPATIONS_CSV, OCCUPATION_CATEGORIES_CSV
from fec.vocabulary.tables import word_list_rows, words

logger = get_logger(__name__)

SONNET = "claude-sonnet-5-5"
OPUS = "claude-opus-5-5"
UNSURE = "UNSURE"
TEXTS_PER_REQUEST = 120
# Every row this command writes starts its source with this: such rows are never shown to the model as examples.
SOURCE_MARK = "categorize.py"

INSTRUCTIONS = """You assign a category to the occupation a political donor wrote on a US FEC filing.

Answer with one category from the list for each text, following the conventions the reviewed examples show.
Read only the text: do not guess a job or a field the text does not name. A rank or role without a field
(CEO, PRESIDENT, OWNER) follows the examples. Answer OTHER when the examples would: no category fits, or the
text names no job. Answer UNSURE only when you cannot tell which category the examples' conventions give.

Categories (a note follows some):
{categories}"""


@dataclass
class Decision:
    """The category given to one text, how it was reached, and the source written beside it."""

    occupation: str
    category: str
    how: str  # sonnet, opus or held
    source: str


def read_new_occupations() -> list[str]:
    """Return the occupations clean.py found without a category that the table still lacks."""
    if not NEW_OCCUPATIONS_CSV.exists():
        raise SystemExit(f"{NEW_OCCUPATIONS_CSV} is missing: run python clean.py first.")
    listed = {row["contributor_occupation"] for row in read_rows(NEW_OCCUPATIONS_CSV)}
    # A text written by an earlier run, before clean.py ran again, is in the table already: it is not asked twice.
    in_table = set(read_occupation_categories(OCCUPATION_CATEGORIES_CSV))
    return sorted(listed - in_table - {""})


# An empty box or a contributor type: no job the model can choose.
_NOT_FOR_A_JOB = words("categories_not_for_a_job")


def read_person_categories() -> list[tuple[str, str]]:
    """Return the categories a person's occupation can take, with their notes, from word_lists.csv."""
    rows = word_list_rows()
    return [
        (row["word"], row["note"])
        for row in rows
        if row["list"] == "category_names" and row["word"] not in _NOT_FOR_A_JOB
    ]


def read_reviewed_examples() -> list[tuple[str, str]]:
    """Return (occupation, category) of the table's rows, leaving out those this command wrote."""
    rows = read_rows(OCCUPATION_CATEGORIES_CSV)
    return [(row["occupation"], row["category"]) for row in rows if not row["source"].startswith(SOURCE_MARK)]


def _system_prompt(categories: list, examples: list, order: str) -> list[dict]:
    listed = "\n".join(f"- {name}" + (f": {note}" if note else "") for name, note in categories)
    if order == "by_text":
        shown = sorted(examples)
    else:
        shown = sorted(examples, key=lambda example: (example[1], example[0]), reverse=True)
    lines = "\n".join(f"{occupation} => {category}" for occupation, category in shown)
    # The examples are the same in every request of one order: they are cached after the first.
    return [
        {"type": "text", "text": INSTRUCTIONS.format(categories=listed)},
        {"type": "text", "text": "Reviewed examples:\n" + lines, "cache_control": {"type": "ephemeral"}},
    ]


def _answer_format(categories: list) -> dict:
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
    return {"type": "json_schema", "schema": schema}


def ask_claude(client: anthropic.Anthropic, model: str, texts: list[str], prompt: dict) -> dict[str, str]:
    """Return {text: category} as the model answers; a text it did not answer is left out."""
    answers = {}
    for start in range(0, len(texts), TEXTS_PER_REQUEST):
        chunk = texts[start : start + TEXTS_PER_REQUEST]
        listed = "\n".join(f"{number}. {text}" for number, text in enumerate(chunk))
        message = client.beta.messages.create(
            model=model,
            max_tokens=16000,
            system=prompt["system"],
            output_config={"effort": prompt["effort"], "format": prompt["format"]},
            messages=[{"role": "user", "content": "Categorize each occupation by its number:\n" + listed}],
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        # A refusal, a cut answer or an answer from a fallback model is no answer: the text becomes doubtful.
        if message.stop_reason != "end_turn" or message.model != model:
            logger.warning("  %s gave no answer for %s texts (%s)", model, len(chunk), message.stop_reason)
            continue
        text = next(block.text for block in message.content if block.type == "text")
        for answer in json.loads(text)["answers"]:
            if 0 <= answer["id"] < len(chunk):
                answers[chunk[answer["id"]]] = answer["category"]
    return answers


def _agreed_answer(text: str, first: dict, second: dict) -> str | None:
    """Return the Sonnet answer when its two answers agree and a word rule naming a category does not differ."""
    answer = first.get(text)
    if answer is None or answer == UNSURE or answer != second.get(text):
        return None
    if category_of_last_word(text) not in ("OTHER", answer):
        return None
    return answer


def find_doubtful(texts: list[str], first: dict, second: dict) -> list[str]:
    """Return the texts whose two answers differ, are UNSURE or missing, or differ from a word rule that names one."""
    return [text for text in texts if _agreed_answer(text, first, second) is None]


def settle_category(text: str, first: dict, second: dict, opus: dict, today: str) -> Decision:
    """Return the category a text gets from the answers, and the source that says how."""
    agreed = _agreed_answer(text, first, second)
    if agreed is not None:
        return Decision(text, agreed, "sonnet", f"{SOURCE_MARK} {today}: proposed, {SONNET}, two answers agree")
    word_rule = category_of_last_word(text)
    earlier = {first.get(text), second.get(text), word_rule} - {None, UNSURE}
    final = opus.get(text)
    if final is not None and final in earlier:
        source = f"{SOURCE_MARK} {today}: proposed, {OPUS} after a doubt, as an earlier answer"
        return Decision(text, final, "opus", source)
    held = f"{SOURCE_MARK} {today}: held, the models did not agree; no row, the category of its last listed word"
    return Decision(text, word_rule, "held", held)


def categorize(client: anthropic.Anthropic, texts: list[str]) -> list[Decision]:
    """Ask the models for each text and settle its category."""
    categories = read_person_categories()
    examples = read_reviewed_examples()
    answer_format = _answer_format(categories)
    by_text = {"system": _system_prompt(categories, examples, "by_text"), "format": answer_format}
    by_category = {"system": _system_prompt(categories, examples, "by_category"), "format": answer_format}
    first = ask_claude(client, SONNET, texts, {**by_text, "effort": "low"})
    second = ask_claude(client, SONNET, list(reversed(texts)), {**by_category, "effort": "low"})
    doubtful = find_doubtful(texts, first, second)
    logger.info("  Doubtful after %s: %s of %s", SONNET, len(doubtful), len(texts))
    opus = ask_claude(client, OPUS, doubtful, {**by_text, "effort": "high"}) if doubtful else {}
    today = date.today().isoformat()
    return [settle_category(text, first, second, opus, today) for text in texts]


def append_table_rows(decisions: list[Decision]) -> None:
    """Add one row per decision not held to the end of occupation_categories.csv, in the file's own line endings.

    A held text gets no row: the models did not agree, so a person decides, and clean.py gives it the category of
    its last listed word meanwhile.
    """
    raw = OCCUPATION_CATEGORIES_CSV.read_bytes()
    line_end = "\r\n" if b"\r\n" in raw else "\n"
    with open(OCCUPATION_CATEGORIES_CSV, "a", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator=line_end)
        for decision in decisions:
            if decision.how != "held":
                writer.writerow([decision.occupation, decision.category, decision.source])


def main() -> None:
    """Categorize the new occupations, or only show the answers for the texts given with --try."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--try", dest="texts", nargs="+", help="show the answers for these texts; write nothing")
    trial = parser.parse_args().texts
    env.load_env()
    if trial:
        texts = sorted({" ".join(text.upper().split()) for text in trial})
    else:
        texts = read_new_occupations()
    if not texts:
        logger.info("No new occupations: nothing to ask.")
        return
    logger.info("Asking Claude about %s occupations", len(texts))
    decisions = categorize(anthropic.Anthropic(), texts)
    for decision in decisions:
        logger.info("  %-40s %-26s %s", decision.occupation[:40], decision.category, decision.how)
    if trial:
        return
    append_table_rows(decisions)
    report = [[d.occupation, d.category, d.how, d.source] for d in decisions]
    write_csv_atomic(
        pd.DataFrame(report, columns=["occupation", "category", "how", "source"]), CATEGORIZED_OCCUPATIONS_CSV
    )
    held = sum(decision.how == "held" for decision in decisions)
    logger.info("Added %s rows to %s", len(decisions) - held, OCCUPATION_CATEGORIES_CSV.name)
    if held:
        logger.info("Held, no row, for a person to read: %s (%s)", held, CATEGORIZED_OCCUPATIONS_CSV.name)
    logger.info("Next: python clean.py")
