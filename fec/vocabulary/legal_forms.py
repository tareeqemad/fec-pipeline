"""The legal forms of a company name (LLC, INC, LLP), from the one list: data/config/word_lists.csv, legal_forms.

Each form has its source in the list. What the code needs is derived here, so a form is written once.
"""

import re

from fec.vocabulary.tables import ordered_words, words

# Longest first, so PLLC is read before LLC and APC before PC.
LEGAL_FORMS = tuple(sorted(ordered_words("legal_forms"), key=lambda form: (-len(form), form)))
# A form that is also a word (CO, PA) proves no company when it stands inside a person's name.
LEGAL_FORMS_NEVER_WORDS = frozenset(LEGAL_FORMS) - words("legal_forms_also_words")
# The form at the end of a name, as it may be written: LLC, L.L.C., "ACME, INC.". CO stays on the name: a name
# the FEC cut short often ends in CO (CHAMBER OF CO), and CO is also Colorado.
_WRITTEN = [r"\.?".join(form) if len(form) <= 4 else form for form in LEGAL_FORMS if form != "CO"]
LEGAL_SUFFIX_RE = re.compile(r",?\s*(?<![A-Z0-9.])(" + "|".join(_WRITTEN) + r")\s*\.?\s*$", re.IGNORECASE)
# A word that makes the text beside a SELF marker a firm: a legal form, or a word such as ASSOCIATES.
FIRM_WORDS = frozenset(LEGAL_FORMS) | words("firm_words")
# The closing words ignored when two employer texts are compared: a legal form, or COMPANY, ENTERPRISES, GROUP.
EMPLOYER_KEY_SUFFIXES = frozenset(LEGAL_FORMS) | words("employer_key_suffix_words")
