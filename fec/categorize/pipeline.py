"""Give each new occupation a category with Claude, and write it as a row of the reviewed table.

Run: python categorize.py              the occupations clean.py listed in data/reports/new_occupations.csv
     python categorize.py --try TEXT   what the model answers for these texts; nothing is written

clean.py never calls a model: it reads data/rules/occupations.csv. This command adds rows to that table and
clean.py is then run again. Only a text the table lacks is asked, so a second run before clean.py writes no row
twice, and a row a person wrote is never touched. A row gives the text a category and nothing else: it names no
wording and no status, the model is offered no category that is a work status, and a text a row would read
otherwise than clean.py read it (filed in an employer box, or in an occupation box clean.py did not show as that
job) is not asked: a person reads it. So a row changes no donor key, employer, status or previous employer. Its
source names this command, the model and the day, and says no person has read it; such rows are never shown to
the model as examples, and a person who writes over one decides.

Steps, in order (main):
    1. read_new_occupations     the texts clean.py found without a row, less those the table has now and those
                                texts_read_otherwise names
    2. ask_claude               Sonnet 5.5, one call per batch, the reviewed rows as examples; the answer must be
                                one of the categories offered; UNSURE, no answer or a refusal writes no row
    3. append_table_rows        data/rules/occupations.csv

How often the single call gives the reviewed category is not measured: the 94% of 2026-12-13 was for the texts on
which two orderings agreed, the others went to Opus. The owner's first real run measures it.
"""

from __future__ import annotations

import argparse
import csv
import json
from datetime import date

import anthropic
import pandas as pd

from fec.cleaning.filing_corrections import apply_filing_corrections, build_filing_corrections
from fec.cleaning.rosters import read_rosters
from fec.cleaning.work.work_fields import STATUS_WORDS, tidy_box_text
from fec.common import settings as env
from fec.common.files import read_pipeline_csv, read_rows
from fec.common.log import get_logger
from fec.common.settings import CLEANED_CSV, NEW_OCCUPATIONS_CSV, OCCUPATIONS_CSV, RAW_CSV
from fec.common.words import word_rows, words
from fec.rules import read_rule_rows

logger = get_logger(__name__)

SONNET = "claude-sonnet-5-5"
UNSURE = "UNSURE"
TEXTS_PER_REQUEST = 120
# Every row this command writes starts its source with this: such rows are never shown to the model as examples.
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
    return read_rule_rows(OCCUPATIONS_CSV.name, OCCUPATIONS_CSV.parent)


def read_new_occupations() -> list[str]:
    """Return the occupations clean.py found without a row that the table still lacks and a row may categorize."""
    if not NEW_OCCUPATIONS_CSV.exists():
        raise SystemExit(f"{NEW_OCCUPATIONS_CSV} is missing: run python clean.py first.")
    listed = {row["contributor_occupation"] for row in read_rows(NEW_OCCUPATIONS_CSV)}
    # A text written by an earlier run, before clean.py ran again, is in the table already: it is not asked twice.
    in_table = {row["text"] for row in _table_rows()}
    read_otherwise = read_texts_read_otherwise()
    for text in sorted((listed - in_table) & read_otherwise):
        logger.info("  %-40s no row: a row would read it otherwise; a person reads it", text[:40])
    return sorted(listed - in_table - read_otherwise - {""})


def read_texts_read_otherwise() -> set[str]:
    """Return texts_read_otherwise of clean.py's input, its output, the filing corrections and the rosters."""
    cleaned = read_pipeline_csv(CLEANED_CSV)
    corrections = build_filing_corrections(read_rule_rows("filing_corrections.csv"))
    roster_employers = read_rosters(set(cleaned["donor_key"]))["employer"]
    return texts_read_otherwise(read_pipeline_csv(RAW_CSV), cleaned, corrections, roster_employers)


def texts_read_otherwise(
    raw: pd.DataFrame, cleaned: pd.DataFrame, corrections: pd.DataFrame, roster_employers: pd.Series
) -> set[str]:
    """Return the texts a row giving only a category would read otherwise than clean.py read them.

    clean.py reads a text with a row of occupations.csv as a job in either box. In an employer box (a filing's, as
    corrected, or a roster's) the row would put a job in the company's place; in an occupation box clean.py did not
    show as that job (a status filed with a slip, the filer's own name, a company, a text that names nothing) it
    would make one. raw and cleaned are clean.py's input and output; corrections is filing_corrections.csv.
    """
    filed = raw[["sub_id", "contributor_employer", "contributor_occupation"]].copy()
    apply_filing_corrections(filed, corrections)
    employer_boxes = pd.concat([filed["contributor_employer"], roster_employers])
    in_employer_box = set(employer_boxes.map(lambda text: tidy_box_text(text, employer=True)))
    occupation_box = filed["contributor_occupation"].map(lambda text: tidy_box_text(text, employer=False))
    shown = filed["sub_id"].map(cleaned.set_index("sub_id")["contributor_occupation"]).fillna("")
    shown_otherwise = set(occupation_box[occupation_box.ne(shown)])
    return (in_employer_box | shown_otherwise) - {""}


def read_person_categories() -> list[tuple[str, str]]:
    """Return the categories the model may give a job, with their notes, from words.csv.

    Neither a category that is no job (an empty box, a contributor type) nor one that is a work status (RETIRED):
    clean.py reads a status category as the filing's status, so only a person writes one.
    """
    left_out = words("categories_not_for_a_job") | STATUS_WORDS
    return [(row["word"], row["note"]) for row in word_rows("category_names") if row["word"] not in left_out]


def read_reviewed_examples(categories: set[str]) -> list[tuple[str, str]]:
    """Return (text, category) of the reviewed rows whose category is offered, leaving out those this command wrote.

    A reviewed row with a category the model may not answer (a status) would show it an answer it cannot give.
    """
    return sorted(
        (row["text"], row["category"])
        for row in _table_rows()
        if row["category"] in categories and not row["source"].startswith(SOURCE_MARK)
    )


def build_request(categories: list[tuple[str, str]], examples: list[tuple[str, str]]) -> dict:
    """Return the system prompt and the answer format every batch is sent with."""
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
    # The examples are the same in every batch: they are cached after the first.
    system = [
        {"type": "text", "text": INSTRUCTIONS.format(categories=listed)},
        {"type": "text", "text": "Reviewed examples:\n" + shown, "cache_control": {"type": "ephemeral"}},
    ]
    return {"system": system, "format": {"type": "json_schema", "schema": schema}}


def ask_claude(client: anthropic.Anthropic, texts: list[str], request: dict, categories: set[str]) -> dict[str, str]:
    """Return {text: category} for the texts the model gave one of the categories; any other answer is left out."""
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
        # A refusal, a cut answer or an answer from a fallback model is no answer: those texts get no row.
        if message.stop_reason != "end_turn" or message.model != SONNET:
            logger.warning("  %s gave no answer for %s texts (%s)", SONNET, len(batch), message.stop_reason)
            continue
        text = next(block.text for block in message.content if block.type == "text")
        for answer in json.loads(text)["answers"]:
            if 0 <= answer["id"] < len(batch) and answer["category"] in categories:
                answers[batch[answer["id"]]] = answer["category"]
    return answers


def append_table_rows(answers: dict[str, str], source: str) -> None:
    """Add one row per answered text to the end of occupations.csv, in the file's own line endings."""
    line_end = "\r\n" if b"\r\n" in OCCUPATIONS_CSV.read_bytes() else "\n"
    with open(OCCUPATIONS_CSV, "a", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator=line_end)
        for text, category in answers.items():
            writer.writerow([text, "", "", category, source])


def main() -> None:
    """Categorize the new occupations, or only show the answers for the texts given with --try."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--try", dest="texts", nargs="+", help="show the answers for these texts; write nothing")
    trial = parser.parse_args().texts
    env.load_env()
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
