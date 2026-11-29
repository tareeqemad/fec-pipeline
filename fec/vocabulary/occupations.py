"""Occupation and employer spellings, the categories in use, and cross-field rules."""

from fec.common.settings import OCCUPATION_CATEGORIES_CSV
from fec.vocabulary.statuses import STATUS_SPELLINGS
from fec.vocabulary.tables import CONFIG_DIR, read_map, words

_nan = float("nan")
# Occupation corrections: a filed spelling, abbreviation or typo and the occupation it means; [CLEAR] marks a
# placeholder that means no occupation. Applied when the text is first read and after each step that can expose one.
CLEAR = "[CLEAR]"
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
# Jobs filed as the employer, besides the occupations, that swap with a company filed as the occupation.
SWAP_JOB_TITLES = words("swap_job_titles")
FINAL_SHORT_OCCUPATIONS = words("final_short_occupations")
WEB_ARTIFACT_OCCUPATIONS = words("web_artifact_occupations")
KNOWN_COMPANY_OCCUPATIONS = words("known_company_occupations")
HOMEMAKER_EMPLOYER_VALUES = words("homemaker_employer_values")
VALID_CATEGORIES = words("category_names")
