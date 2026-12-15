import json
from types import SimpleNamespace

from fec.categorize import pipeline as categorize
from fec.cleaning.work.occupation_categories import category_of_last_word

TODAY = "2026-12-13"


def test_two_agreeing_answers_stand():
    first = {"PIANO TEACHER": "EDUCATION"}
    decision = categorize.settle_category("PIANO TEACHER", first, dict(first), {}, TODAY)
    assert (decision.category, decision.how) == ("EDUCATION", "sonnet")
    assert decision.source.startswith(categorize.SOURCE_MARK)


def test_answers_that_differ_are_doubtful():
    first, second = {"ACCOUNT": "SALES / MARKETING"}, {"ACCOUNT": "MANAGEMENT"}
    assert categorize.find_doubtful(["ACCOUNT"], first, second) == ["ACCOUNT"]


def test_unsure_and_missing_answers_are_doubtful():
    first = {"GP": categorize.UNSURE}
    assert categorize.find_doubtful(["GP", "VCIO"], first, dict(first)) == ["GP", "VCIO"]


def test_an_answer_against_the_word_rule_is_doubtful():
    # NURSE is a listed word: an agreed answer that is not its category is checked by Opus.
    first = {"NIGHT NURSE": "EDUCATION"}
    assert categorize.find_doubtful(["NIGHT NURSE"], first, dict(first)) == ["NIGHT NURSE"]


def test_opus_stands_only_beside_an_earlier_answer():
    first, second = {"AD EXECUTIVE": "SALES / MARKETING"}, {"AD EXECUTIVE": "EXECUTIVE / C-SUITE"}
    agreed = categorize.settle_category("AD EXECUTIVE", first, second, {"AD EXECUTIVE": "SALES / MARKETING"}, TODAY)
    assert (agreed.category, agreed.how) == ("SALES / MARKETING", "opus")
    other = categorize.settle_category("AD EXECUTIVE", first, second, {"AD EXECUTIVE": "CONSULTING"}, TODAY)
    assert other.how == "held"
    assert other.category == category_of_last_word("AD EXECUTIVE")


def _reply(model, stop_reason, answers):
    text = json.dumps({"answers": answers})
    return SimpleNamespace(model=model, stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)])


def _client(reply):
    create = lambda **params: reply  # noqa: E731
    return SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))


def test_answers_are_read_by_number():
    reply = _reply(categorize.SONNET, "end_turn", [{"id": 1, "category": "LEGAL"}, {"id": 0, "category": "OTHER"}])
    answers = categorize.ask_claude(
        _client(reply), categorize.SONNET, ["LOAFER", "ATTORNEY"], {"system": [], "effort": "low", "format": {}}
    )
    assert answers == {"LOAFER": "OTHER", "ATTORNEY": "LEGAL"}


def test_a_refusal_or_another_model_gives_no_answer():
    texts = ["ATTORNEY"]
    prompt = {"system": [], "effort": "low", "format": {}}
    refused = _reply(categorize.SONNET, "refusal", [{"id": 0, "category": "LEGAL"}])
    assert categorize.ask_claude(_client(refused), categorize.SONNET, texts, prompt) == {}
    fallback = _reply("claude-sonnet-5", "end_turn", [{"id": 0, "category": "LEGAL"}])
    assert categorize.ask_claude(_client(fallback), categorize.SONNET, texts, prompt) == {}


def test_rows_are_appended_in_the_file_line_endings(tmp_path, monkeypatch):
    table = tmp_path / "occupation_categories.csv"
    table.write_bytes(b"occupation,category,source\r\nACTUARY,INSURANCE,reviewed\r\n")
    monkeypatch.setattr(categorize, "OCCUPATION_CATEGORIES_CSV", table)
    decision = categorize.Decision("PIANO TEACHER", "EDUCATION", "sonnet", "categorize.py 2026-12-13: x, y")
    categorize.append_table_rows([decision])
    assert table.read_bytes().endswith(b'PIANO TEACHER,EDUCATION,"categorize.py 2026-12-13: x, y"\r\n')


def test_rows_it_wrote_are_never_examples(tmp_path, monkeypatch):
    table = tmp_path / "occupation_categories.csv"
    table.write_text("occupation,category,source\nACTUARY,INSURANCE,reviewed\nTUTOR,EDUCATION,categorize.py x\n")
    monkeypatch.setattr(categorize, "OCCUPATION_CATEGORIES_CSV", table)
    assert categorize.read_reviewed_examples() == [("ACTUARY", "INSURANCE")]
