import json
from types import SimpleNamespace

from fec.categorize import pipeline as categorize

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


def test_opus_stands_only_beside_an_earlier_answer():
    first, second = {"AD EXECUTIVE": "SALES / MARKETING"}, {"AD EXECUTIVE": "EXECUTIVE / C-SUITE"}
    agreed = categorize.settle_category("AD EXECUTIVE", first, second, {"AD EXECUTIVE": "SALES / MARKETING"}, TODAY)
    assert (agreed.category, agreed.how) == ("SALES / MARKETING", "opus")
    other = categorize.settle_category("AD EXECUTIVE", first, second, {"AD EXECUTIVE": "CONSULTING"}, TODAY)
    assert other.how == "held"
    assert other.category == ""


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
    table = tmp_path / "occupations.csv"
    table.write_bytes(b"text,occupation,status,category,source\r\nACTUARY,,,INSURANCE,reviewed\r\n")
    monkeypatch.setattr(categorize, "OCCUPATIONS_CSV", table)
    decision = categorize.Decision("PIANO TEACHER", "EDUCATION", "sonnet", "categorize.py 2026-12-13: x, y")
    categorize.append_table_rows([decision])
    assert table.read_bytes().endswith(b'PIANO TEACHER,,,EDUCATION,"categorize.py 2026-12-13: x, y"\r\n')


def test_rows_it_wrote_are_never_examples(tmp_path, monkeypatch):
    table = tmp_path / "occupations.csv"
    table.write_text(
        "text,occupation,status,category,source\nACTUARY,,,INSURANCE,reviewed\nTUTOR,,,EDUCATION,categorize.py x\n"
        "ATTY,ATTORNEY,,,reviewed\n"
    )
    monkeypatch.setattr(categorize, "OCCUPATIONS_CSV", table)
    assert categorize.read_reviewed_examples() == [("ACTUARY", "INSURANCE")]


class _FakeClient:
    """Answer each listed text from a fixed table per model, as the API would."""

    def __init__(self, answers_by_model):
        self.answers_by_model = answers_by_model
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, model, messages, **_params):
        listed = messages[0]["content"].splitlines()[1:]
        answers = []
        for line in listed:
            number, text = line.split(". ", 1)
            answers.append({"id": int(number), "category": self.answers_by_model[model].get(text, categorize.UNSURE)})
        return _reply(model, "end_turn", answers)


def test_a_second_run_before_clean_writes_no_row_twice_and_a_held_text_gets_none(tmp_path, monkeypatch):
    table = tmp_path / "occupations.csv"
    table.write_text("text,occupation,status,category,source\nACTUARY,,,INSURANCE,reviewed\n")
    new_occupations = tmp_path / "new_occupations.csv"
    new_occupations.write_text("contributor_occupation,rows,amount\nPIANO TEACHER,2,500\nZORBLAT,1,250\n")
    report = tmp_path / "categorized_occupations.csv"
    client = _FakeClient(
        {
            categorize.SONNET: {"PIANO TEACHER": "EDUCATION", "ZORBLAT": categorize.UNSURE},
            categorize.OPUS: {"ZORBLAT": "LEGAL"},
        }
    )
    monkeypatch.setattr(categorize, "OCCUPATIONS_CSV", table)
    monkeypatch.setattr(categorize, "NEW_OCCUPATIONS_CSV", new_occupations)
    monkeypatch.setattr(categorize, "CATEGORIZED_OCCUPATIONS_CSV", report)
    monkeypatch.setattr(categorize.anthropic, "Anthropic", lambda: client)
    monkeypatch.setattr(categorize.env, "load_env", lambda: None)
    monkeypatch.setattr("sys.argv", ["categorize.py"])

    categorize.main()
    categorize.main()

    rows = table.read_text().splitlines()
    assert [row.split(",")[0] for row in rows] == ["text", "ACTUARY", "PIANO TEACHER"]
    assert "proposed" in rows[2]
    # The held text stays in the report of the run that asked it, and is asked again on the next run.
    assert "ZORBLAT" in report.read_text()
