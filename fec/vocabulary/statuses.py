"""The statuses a work box can hold, the texts that are no answer, and employer patterns."""

from fec.vocabulary.tables import CONFIG_DIR, ordered_words, read_map, words

# Occupations that are really life statuses.
STATUS_WORDS = words("status_words")
# A text that means a status, in either work box: MYSELF, JOBLESS. The slips found in the filings join it while
# they are cleaned (fec.cleaning.work.status_spellings). No HOMEMAKER: the work fields read it with the occupation.
STATUS_SPELLINGS = read_map(CONFIG_DIR / "status_spellings.csv")
# A box that holds no answer at all (N/A, NONE, INFORMATION REQUESTED): emptied when the text is first read.
MISSING_VALUES = words("missing_values")
# Values that are not occupations; HOUSEWIFE becomes HOMEMAKER.
SKIP_OCCUPATIONS = (STATUS_WORDS - {"HOUSEWIFE"}) | {""}
# Texts that leave a work box open: the statuses, the missing values and a few placeholders.
SKIP_EMPLOYERS = SKIP_OCCUPATIONS | MISSING_VALUES | words("skip_employers_own")
# An employer box that names no employer: a missing value, a refusal (PRIVATE), a placeholder (VARIOUS).
REFUSAL_EMPLOYERS = MISSING_VALUES | words("refusal_employers")
# Employer abbreviations that are real companies; confirmed entries only.
OK_SHORT_EMPLOYERS = words("ok_short_employers")
# Structural junk checked against the whole uppercased employer value: symbols, dates, numbers, masked digits.
JUNK_EMPLOYER_RE = "^(?:" + "|".join(ordered_words("junk_employer_patterns")) + ")$"
# Whole-value admin notes and refusals; company names stay.
ADMIN_NOTE_EMPLOYER_RE = "^(?:" + "|".join(ordered_words("admin_note_employer_patterns")) + ")$"
