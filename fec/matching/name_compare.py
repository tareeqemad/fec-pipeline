"""Normalize fields and compare name variants for donor matching."""

from rapidfuzz.distance import Levenshtein

from fec.cleaning.work.company_names import company_spelling_key
from fec.common.text import WORD_TOKEN_RE
from fec.common.words import word_rows, words

GENERATION_SUFFIXES = words("generation_suffixes")
NAME_SUFFIXES = GENERATION_SUFFIXES | words("credential_suffixes")
# A first name -> the full names it is short for: JON is JOHN or JONATHAN, so a word may have several rows.
FULL_NAMES: dict[str, set] = {}
for _row in word_rows("nicknames"):
    FULL_NAMES.setdefault(_row["word"], set()).add(_row["means"])
# First names that look alike but name different people (DAN / DANA).
_BLOCKED_FIRST_PAIRS = {frozenset((row["word"], row["means"])) for row in word_rows("different_first_names")}


def extract_generational_suffix(name: str) -> str:
    """Return a JR/SR/roman suffix from either side of the comma."""
    last, _, first = str(name or "").strip().upper().partition(",")
    found = set()
    for part in (last, first):
        tokens = WORD_TOKEN_RE.findall(part)
        if tokens and tokens[-1] in GENERATION_SUFFIXES:
            found.add(tokens[-1])
    return found.pop() if len(found) == 1 else ""


def filed_name_words(name: str) -> frozenset:
    """Every word of the filed name, initials included, whatever the order."""
    tokens = WORD_TOKEN_RE.findall(str(name or "").upper())
    return frozenset(token for token in tokens if token not in NAME_SUFFIXES)


def normalize_name(name: str) -> str:
    """Normalize to LAST|FIRST (drop middle, suffixes, apostrophes); read_name already took every period out."""
    name = str(name or "").strip().upper()
    if "," not in name:
        return name
    last, first_raw = name.split(",", 1)
    last_words = [word for word in last.split() if word not in NAME_SUFFIXES]
    last = " ".join(last_words).replace("'", "").strip()
    first_parts = [part for part in first_raw.split() if part not in NAME_SUFFIXES]
    first = first_parts[0] if first_parts else ""
    return f"{last}|{first}"


def extract_middle(name: str) -> str:
    """Extract middle name/initial from full name."""
    name = str(name or "").strip().upper()
    if "," not in name:
        return ""
    parts = name.split(",", 1)[1].split()
    parts = [part for part in parts if part not in NAME_SUFFIXES and not part.startswith("(")]
    return parts[1] if len(parts) > 1 else ""


def normalize_employer(employer: str) -> str:
    """Return the employer as donor matching compares it: without THE, a closing legal form and apostrophes."""
    return company_spelling_key(str(employer or "").replace("'", ""))


def normalize_committee_name(name: str) -> str:
    """Return a committee's or an organisation's name without dots and spaces; cleaning already cut its tail."""
    return str(name or "").upper().replace(".", "").replace(" ", "").strip()


def first_names_may_match(norm_name_a: str, norm_name_b: str) -> bool:
    """Tell whether two different LAST|FIRST names of one surname have nickname, near or short first names.

    A short form is a first name of three letters or more that begins the other and is at most two letters
    shorter (CHRIS, CHRISTA); a shorter one is a nickname row (TIM, TIMOTHY). Both names are read alone: which
    other first names this file holds changes nothing (2026-12-16).
    """
    first_a = norm_name_a.split("|", 1)[1]
    first_b = norm_name_b.split("|", 1)[1]
    if not first_a or not first_b or frozenset((first_a, first_b)) in _BLOCKED_FIRST_PAIRS:
        return False
    if ({first_a} | FULL_NAMES.get(first_a, set())) & ({first_b} | FULL_NAMES.get(first_b, set())):
        return True
    distance = Levenshtein.distance(first_a, first_b)
    if distance <= 1 and len(first_a) >= 3 and len(first_b) >= 3:
        return True
    short, long = (first_a, first_b) if len(first_a) <= len(first_b) else (first_b, first_a)
    return len(short) >= 3 and long.startswith(short) and distance == 2


def is_surname_variant(last_a: str, last_b: str) -> bool:
    """Tell whether two different surnames of four letters or more are at most two edits apart (KHODAR, KHODARI)."""
    return min(len(last_a), len(last_b)) >= 4 and Levenshtein.distance(last_a, last_b) <= 2
