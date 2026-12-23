"""The campaign an earmarked gift is for."""

import re

_EARMARK_RE = re.compile(r"^(?:EARMARK(?:ED)? FOR )+(.*?)\s*\((C\d{8})\)")


# Return the committee an earmarked gift goes to: ID, name.
def read_earmark(text: str) -> tuple[str, str]:
    found = _EARMARK_RE.match(text or "")
    return (found[2], found[1]) if found else ("", "")
