"""Hard rules of reading the model's categories."""

import json
from types import SimpleNamespace

from fec import categorize


def test_a_text_given_two_categories_gets_none():
    given = [(0, "FINANCE"), (0, "HEALTHCARE"), (1, "LEGAL"), (1, "LEGAL"), (2, "UNSURE"), (7, "LEGAL")]
    text = json.dumps({"answers": [{"id": number, "category": category} for number, category in given]})
    message = SimpleNamespace(content=[SimpleNamespace(type="text", text=text)])
    assert categorize.read_batch_answers(message, ["BROKER", "ATTORNEY", "NONE"]) == {"ATTORNEY": "LEGAL"}
