"""The campaign an earmarked gift is for."""

import re

_EARMARK_RE = re.compile(r"^(?:EARMARK(?:ED)?\s+FOR\s+)+(.*?)\s*\(\s*(C\d{8})\s*\)", re.IGNORECASE)


# Return the committee an earmarked gift goes to: ID, name.
def read_earmark(text: str) -> tuple[str, str]:
    text = (text or "").strip()
    found = _EARMARK_RE.match(text)
    if not found or len(set(re.findall(r"\bC\d{8}\b", text.upper()))) != 1:
        return "", ""
    return found[2].upper(), found[1].strip()


# Recognize earmarks even when the number is missing.
def mentions_earmark(text: str) -> bool:
    return bool(re.search(r"\b(?:EARMARK(?:ED)?|EARKED)\b", text or "", re.IGNORECASE))
