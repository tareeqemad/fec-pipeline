import json
import shutil
from types import SimpleNamespace

import pandas as pd

from fec.categorize import pipeline as categorize
from fec.cleaning.filing_corrections import apply_filing_corrections
from fec.cleaning.work.work_fields import tidy_box_text
from fec.common.files import read_pipeline_csv
from fec.common.settings import DONOR_KEYS_CSV, RAW_CSV, RULES_DIR
from fec.rules import read_rule_rows, read_rules
from tests.fixtures.build_golden import clean_sample, read_sample

CATEGORIES = {"LEGAL", "OTHER", "EDUCATION"}
REQUEST = {"system": [], "format": {}}


def _reply(model, stop_reason, answers):
    text = json.dumps({"answers": answers})
    return SimpleNamespace(model=model, stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)])


def _client(reply):
    create = lambda **params: reply  # noqa: E731
    return SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))


def test_answers_are_read_by_number():
    reply = _reply(categorize.SONNET, "end_turn", [{"id": 1, "category": "LEGAL"}, {"id": 0, "category": "OTHER"}])
    answers = categorize.ask_claude(_client(reply), ["LOAFER", "ATTORNEY"], REQUEST, CATEGORIES)
    assert answers == {"LOAFER": "OTHER", "ATTORNEY": "LEGAL"}


def test_unsure_or_an_answer_that_is_no_category_gives_no_answer():
    reply = _reply(
        categorize.SONNET, "end_turn", [{"id": 0, "category": categorize.UNSURE}, {"id": 1, "category": "PILOT"}]
    )
    assert categorize.ask_claude(_client(reply), ["GP", "AVIATOR"], REQUEST, CATEGORIES) == {}


def test_a_refusal_or_another_model_gives_no_answer():
    texts = ["ATTORNEY"]
    refused = _reply(categorize.SONNET, "refusal", [{"id": 0, "category": "LEGAL"}])
    assert categorize.ask_claude(_client(refused), texts, REQUEST, CATEGORIES) == {}
    fallback = _reply("claude-sonnet-5", "end_turn", [{"id": 0, "category": "LEGAL"}])
    assert categorize.ask_claude(_client(fallback), texts, REQUEST, CATEGORIES) == {}


def test_rows_are_appended_in_the_file_line_endings(tmp_path, monkeypatch):
    table = tmp_path / "occupations.csv"
    table.write_bytes(b"text,occupation,status,category,source\r\nACTUARY,,,INSURANCE,reviewed\r\n")
    monkeypatch.setattr(categorize, "OCCUPATIONS_CSV", table)
    categorize.append_table_rows({"PIANO TEACHER": "EDUCATION"}, "categorize.py 2026-12-13: x, y")
    assert table.read_bytes().endswith(b'PIANO TEACHER,,,EDUCATION,"categorize.py 2026-12-13: x, y"\r\n')


def test_rows_it_wrote_are_never_examples(tmp_path, monkeypatch):
    table = tmp_path / "occupations.csv"
    table.write_text(
        "text,occupation,status,category,source\nACTUARY,,,INSURANCE,reviewed\nTUTOR,,,EDUCATION,categorize.py x\n"
        "ATTY,ATTORNEY,,,reviewed\n"
    )
    monkeypatch.setattr(categorize, "OCCUPATIONS_CSV", table)
    assert categorize.read_reviewed_examples({"INSURANCE", "EDUCATION"}) == [("ACTUARY", "INSURANCE")]


def test_no_status_is_offered_and_no_example_shows_one(tmp_path, monkeypatch):
    offered = {name for name, _ in categorize.read_person_categories()}
    assert "OTHER" in offered
    assert not offered & categorize.STATUS_WORDS
    table = tmp_path / "occupations.csv"
    table.write_text("text,occupation,status,category,source\nACTUARY,,,INSURANCE,reviewed\nRETIREE,,,RETIRED,read\n")
    monkeypatch.setattr(categorize, "OCCUPATIONS_CSV", table)
    assert categorize.read_reviewed_examples(offered) == [("ACTUARY", "INSURANCE")]


class _FakeClient:
    """Answer each listed text from a fixed table, as the API would."""

    def __init__(self, answers):
        self.answers = answers
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, model, messages, **_params):
        listed = messages[0]["content"].splitlines()[1:]
        answers = []
        for line in listed:
            number, text = line.split(". ", 1)
            answers.append({"id": int(number), "category": self.answers.get(text, categorize.UNSURE)})
        return _reply(model, "end_turn", answers)


def test_a_second_run_writes_no_row_twice_and_asks_no_text_read_otherwise(tmp_path, monkeypatch):
    table = tmp_path / "occupations.csv"
    person_rows = (
        "text,occupation,status,category,source\nACTUARY,,,INSURANCE,reviewed\nRETIERD,RETIRED,RETIRED,,read\n"
    )
    table.write_text(person_rows)
    new_occupations = tmp_path / "new_occupations.csv"
    new_occupations.write_text(
        "contributor_occupation,rows,amount\nPIANO TEACHER,2,500\nZORBLAT,1,250\nACTUARY,1,100\nACME,1,50\n"
    )
    client = _FakeClient({"PIANO TEACHER": "EDUCATION", "ACTUARY": "LEGAL", "ACME": "OTHER"})
    # ACME is filed in an employer box too: a row would read it there as a job.
    monkeypatch.setattr(categorize, "read_texts_read_otherwise", lambda: {"ACME"})
    monkeypatch.setattr(categorize, "OCCUPATIONS_CSV", table)
    monkeypatch.setattr(categorize, "NEW_OCCUPATIONS_CSV", new_occupations)
    monkeypatch.setattr(categorize.anthropic, "Anthropic", lambda: client)
    monkeypatch.setattr(categorize.env, "load_env", lambda: None)
    monkeypatch.setattr("sys.argv", ["categorize.py"])

    categorize.main()
    categorize.main()

    text = table.read_text()
    assert text.startswith(person_rows)
    added = text[len(person_rows) :].splitlines()
    # One row for the text it was sure of; the person's ACTUARY row stays; the unsure ZORBLAT and ACME get none.
    assert len(added) == 1
    assert added[0].startswith("PIANO TEACHER,,,EDUCATION,categorize.py ")
    assert added[0].endswith("not read by the owner")


# Four donors whose occupation box held a text no row had on 2026-12-16: BANAFSHE, PAYUM files that text in his
# employer box too (the shared employer joins his two filings); ZEITOUNI, AUSPITZ and PARTRICH file it as a job.
LISTED_DONORS = {"79a7c28d39be", "57ab617fd7cf", "05483a875863", "71fb97c689b4"}


def _golden_sample_and_listed_donors() -> tuple[pd.DataFrame, dict]:
    raw, earlier_keys = read_sample()
    keys = pd.read_csv(DONOR_KEYS_CSV, dtype=str, keep_default_na=False)
    listed = dict(keys.loc[keys["donor_key"].isin(LISTED_DONORS), ["sub_id", "donor_key"]].to_numpy())
    filed = read_pipeline_csv(RAW_CSV)
    raw = pd.concat([raw, filed[filed["sub_id"].isin(listed)]], ignore_index=True)
    return raw, {**earlier_keys, **listed}


def test_its_rows_change_only_the_category(tmp_path, monkeypatch):
    """Every text these filings hold in either box that the table lacks, answered OTHER: the worst case."""
    raw, earlier_keys = _golden_sample_and_listed_donors()
    rules = read_rules()
    before = clean_sample(raw, earlier_keys)
    filed = raw.copy()
    apply_filing_corrections(filed, rules.filing_corrections)
    boxes = {tidy_box_text(text, employer=True) for text in filed["contributor_employer"]}
    boxes |= {tidy_box_text(text, employer=False) for text in filed["contributor_occupation"]}
    asked = boxes - {row["text"] for row in read_rule_rows("occupations.csv")} - {""}
    read_otherwise = categorize.texts_read_otherwise(raw, before, rules.filing_corrections, pd.Series(dtype=object))
    written = asked - read_otherwise
    assert "PAYUM RYAN BANAFSHE" in read_otherwise
    assert {"ACMIO", "REMD", "MANAGING MEMBER/CO-FOUNDER"} <= written

    shutil.copytree(RULES_DIR, tmp_path / "rules")
    monkeypatch.setattr(categorize, "OCCUPATIONS_CSV", tmp_path / "rules" / "occupations.csv")
    categorize.append_table_rows(dict.fromkeys(sorted(written), "OTHER"), "categorize.py test")
    monkeypatch.setattr("fec.rules.read_rules", lambda: read_rules(tmp_path / "rules"))
    after = clean_sample(raw, earlier_keys)

    changed = before.fillna("").ne(after.fillna(""))
    assert set(before.columns[changed.any()]) == {"occupation_category"}
    assert set(after.loc[changed["occupation_category"], "contributor_occupation"]) <= written
    assert set(after.loc[changed["occupation_category"], "occupation_category"]) == {"OTHER"}
