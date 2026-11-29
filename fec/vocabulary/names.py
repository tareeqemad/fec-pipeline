"""The name patterns read while cleaning contributor names."""

import re

# Individual names in FEC "LASTNAME, F..." form.
INDIV_NAME_RE = re.compile(r"^[A-Z][\w\s.'\-()`;]*,\s*[A-Z]")
# Trailing junk on committee names, but not legal suffixes.
COMM_TAIL_RE = re.compile(r",\s+(?!INC|LLC|LLP|CORP|JR|SR|PA\s*$)[A-Z][A-Z.\s]{0,30}$")
