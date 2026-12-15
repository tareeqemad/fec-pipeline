"""The words of the two work boxes: statuses, texts that are no answer, jobs that are no employer, occupations.

A list one file alone reads is read there with words(); what several files share, or is built from other lists,
is here.
"""

import re

from fec.common.files import CLEAR
from fec.common.settings import OCCUPATION_CATEGORIES_CSV
from fec.vocabulary.tables import CONFIG_DIR, ordered_words, read_map, words

# Occupations that are really life statuses.
STATUS_WORDS = words("status_words")
# A text that means a status, in either work box: MYSELF, JOBLESS. A status filed with a slip (RETIERD) is read by
# fec.cleaning.work.status_spellings. No HOMEMAKER: the work fields read it with the occupation.
STATUS_SPELLINGS = read_map(CONFIG_DIR / "status_spellings.csv")
# A box that holds no answer at all (N/A, NONE, INFORMATION REQUESTED): emptied when the text is first read.
MISSING_VALUES = words("missing_values")
# Values that are not occupations; HOUSEWIFE becomes HOMEMAKER.
SKIP_OCCUPATIONS = (STATUS_WORDS - {"HOUSEWIFE"}) | {""}
# Texts that leave a work box open: the statuses, the missing values and a few placeholders.
SKIP_EMPLOYERS = SKIP_OCCUPATIONS | MISSING_VALUES | words("skip_employers_own")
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
NOT_REAL_EMPLOYER = (
    words("not_real_employer_own")
    | SKIP_EMPLOYERS
    | REFUSAL_EMPLOYERS
    # A text that only spells a status (SLEF, UCLA RETIRED, RETIREFT) names no company.
    | frozenset(STATUS_SPELLINGS)
    | words("retired_words")
    | JOBS_AS_EMPLOYER
    | ROLE_AS_EMPLOYER
    | SECTOR_AS_EMPLOYER
)
# The last word of a job title names the job (MANAGER, ATTORNEY); the words before it only qualify it (SENIOR).
JOB_TITLE_HEADS = words("job_title_main_words")
JOB_TITLE_MODIFIERS = words("job_title_extra_words")

_nan = float("nan")
# Occupation corrections: a filed spelling, abbreviation or typo and the occupation it means; [CLEAR] marks a
# placeholder that means no occupation. Applied when the text is first read.
OCCUPATION_CORRECTIONS = {
    written: (None if occupation == CLEAR else occupation)
    for written, occupation in read_map(CONFIG_DIR / "occupation_corrections.csv").items()
}
# The same corrections without the placeholders, for text replacement.
TEXT_CORRECTIONS = {written: occupation for written, occupation in OCCUPATION_CORRECTIONS.items() if occupation}
# The status spellings first; occupation rows override them.
OCCUPATION_SPELLINGS = {
    **STATUS_SPELLINGS,
    **{written: (_nan if occupation is None else occupation) for written, occupation in OCCUPATION_CORRECTIONS.items()},
}
# Each occupation text's category; a text not listed is read by its words (fec.cleaning.work.occupation_categories).
OCCUPATION_CATEGORIES = read_map(OCCUPATION_CATEGORIES_CSV)
# The category a word gives an unlisted occupation text: SURGEON, MEDICAL / HEALTHCARE.
OCCUPATION_CATEGORY_WORDS = read_map(CONFIG_DIR / "occupation_category_words.csv")
# The employer a status occupation gives when the employer box names none.
EMPLOYER_FROM_OCCUPATION = read_map(CONFIG_DIR / "employer_from_occupation.csv")
EMPLOYER_FROM_CATEGORY = {
    category: EMPLOYER_FROM_OCCUPATION[category]
    for category in ("RETIRED", "NOT EMPLOYED", "HOMEMAKER", "STUDENT", "SELF-EMPLOYED")
}
VALID_CATEGORIES = words("category_names")
