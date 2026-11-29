"""A loose key for comparing two employer texts."""

import re

from fec.common.text import WORD_TOKEN_RE
from fec.vocabulary.legal_forms import EMPLOYER_KEY_SUFFIXES
from fec.vocabulary.tables import CONFIG_DIR, ordered_words, read_map

# Abbreviations folded for grouping only; ASSOC is deliberately absent.
_KEY_TOKEN_EXPANSIONS = read_map(CONFIG_DIR / "employer_key_expansions.csv")
# AMAZON.COM is AMAZON.
_WEB_ENDING_RE = re.compile(r"\.(?:" + "|".join(ordered_words("web_endings")) + r")\b")


def employer_text_key(name: str) -> str:
    """Return the words of an employer text glued together: no punctuation, AND, leading THE or closing legal form."""
    key = name.strip().upper()
    key = _WEB_ENDING_RE.sub("", key)
    # Dotted letters are one word: P.C. is PC.
    key = re.sub(r"[&$]", " AND ", key.replace(".", ""))
    key = re.sub(r"^\s*THE\b", "", key)
    key = re.sub(r"\bAND\b", " ", key)
    words = WORD_TOKEN_RE.findall(" ".join(_KEY_TOKEN_EXPANSIONS.get(token, token) for token in key.split()))
    # One word always stays: LLC alone is a name.
    while len(words) > 1 and words[-1] in EMPLOYER_KEY_SUFFIXES:
        words.pop()
    return "".join(words)
