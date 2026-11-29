"""The words that name a job, a role or a field: none of them is an employer."""

from fec.vocabulary.statuses import REFUSAL_EMPLOYERS, SKIP_EMPLOYERS, STATUS_SPELLINGS
from fec.vocabulary.tables import words

# A job filed as the employer: an occupation (ATTORNEY), a field (REAL ESTATE), a trade (CATERER), a profession
# (CHIROPRACTOR). It goes to the occupation; no company is named.
JOBS_AS_EMPLOYER = words("jobs_as_employer")
# Role words as employer; the company is often in occupation.
ROLE_AS_EMPLOYER = words("roles")
# Industry words instead of a company: employer nulled.
SECTOR_AS_EMPLOYER = words("sectors")
# Employer words that themselves say the filer works for themselves.
SELF_EMPLOYMENT_WORDS = words("self_employment_words")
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
# A company name one letter from a head is read as a slip of it, so this list stays short: with PARTNER in it,
# GARTNER was no employer.
JOB_TITLE_HEADS = words("job_title_main_words")
JOB_TITLE_MODIFIERS = words("job_title_extra_words")
