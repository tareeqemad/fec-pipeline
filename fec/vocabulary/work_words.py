"""The words of the two work boxes: statuses, texts that are no answer, jobs that are no employer, occupations.

A list one file alone reads is read there with words(); what several files share, or is built from other lists,
is here.
"""

import re

from fec.common.words import ordered_words, words

# Occupations that are really life statuses.
STATUS_WORDS = words("status_words")
# A box that holds no answer at all (N/A, NONE, INFORMATION REQUESTED): emptied when the text is first read.
MISSING_VALUES = words("missing_values")
# Values that are not occupations: the statuses, and an empty box.
SKIP_OCCUPATIONS = STATUS_WORDS | {""}
# Texts that leave a work box open: the statuses, the missing values and a few placeholders.
SKIP_EMPLOYERS = SKIP_OCCUPATIONS | MISSING_VALUES
# An employer box that names no employer: a missing value, a refusal (PRIVATE), a placeholder (VARIOUS).
REFUSAL_EMPLOYERS = MISSING_VALUES | words("refusal_employers")
# Structural junk checked against the whole uppercased employer value: symbols, dates, numbers, masked digits.
JUNK_EMPLOYER_RE = re.compile("^(?:" + "|".join(ordered_words("junk_employer_patterns")) + ")$")
# Whole-value admin notes and refusals; company names stay.
ADMIN_NOTE_EMPLOYER_RE = re.compile("^(?:" + "|".join(ordered_words("admin_note_employer_patterns")) + ")$")

# A job filed as the employer: an occupation (ATTORNEY), a field (REAL ESTATE), a trade (CATERER), a profession
# (CHIROPRACTOR). It goes to the occupation; no company is named.
JOBS_AS_EMPLOYER = words("jobs_as_employer")
# Role words as employer; the company is often in occupation.
ROLE_AS_EMPLOYER = words("roles")
# Industry words instead of a company: employer nulled.
SECTOR_AS_EMPLOYER = words("sectors")
# The shared answer to "is this string a company?".
NOT_REAL_EMPLOYER = SKIP_EMPLOYERS | REFUSAL_EMPLOYERS | JOBS_AS_EMPLOYER | ROLE_AS_EMPLOYER | SECTOR_AS_EMPLOYER
# The last word of a job title names the job (MANAGER, ATTORNEY); the words before it only qualify it (SENIOR).
JOB_TITLE_HEADS = words("job_title_main_words")
JOB_TITLE_MODIFIERS = words("job_title_extra_words")

# Every category an occupation can take.
VALID_CATEGORIES = words("category_names")
