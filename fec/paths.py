"""Every file and folder the stages read or write."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
OUTPUT_DIR = DATA_DIR / "output"
RULES_DIR = DATA_DIR / "rules"
REFERENCE_DIR = DATA_DIR / "reference"
CONFIG_DIR = DATA_DIR / "config"
CACHE_DIR = DATA_DIR / "cache"
REPORTS_DIR = DATA_DIR / "reports"

ENV_FILE = PROJECT_ROOT / ".env"
WORDS = CONFIG_DIR / "words.csv"

RAW_FILINGS = RAW_DIR / "contributions.csv"
REPLACED_FILINGS = RAW_DIR / "replaced_filings.csv"

CLEANED_FILINGS = OUTPUT_DIR / "contributions_cleaned.csv"
CLEANED_OFFICES = OUTPUT_DIR / "employer_offices_cleaned.csv"

IDENTITY_RULES = RULES_DIR / "identity_rules.csv"
ADDRESS_RULES = RULES_DIR / "address_rules.csv"
EMPLOYER_RULES = RULES_DIR / "employer_rules.csv"
FILING_CORRECTIONS = RULES_DIR / "filing_corrections.csv"
OCCUPATIONS = RULES_DIR / "occupations.csv"

ORGANIZATION_RECEIPTS = REFERENCE_DIR / "organization_receipts.csv"
ALIAS_RECEIPTS = REFERENCE_DIR / "alias_receipts.csv"
COMMITTEE_KEYS = REFERENCE_DIR / "committee_keys.csv"
COMMITTEES = REFERENCE_DIR / "committees.csv"
EMPLOYER_LOCATIONS = REFERENCE_DIR / "employer_locations.csv"
LEADERSHIP = REFERENCE_DIR / "leadership.csv"
STATES = REFERENCE_DIR / "us_states.csv"

DATABASE_SCHEMA = PROJECT_ROOT / "fec" / "database" / "schema.sql"

GEOCODE_CACHE = CACHE_DIR / "geocode_cache.json"
DONOR_KEYS_CACHE = CACHE_DIR / "donor_keys.csv"

NEW_OCCUPATIONS_REPORT = REPORTS_DIR / "new_occupations.csv"
EMPLOYER_SPELLINGS_REPORT = REPORTS_DIR / "employer_spellings.csv"
IDENTITY_PROPOSALS_REPORT = REPORTS_DIR / "identity_proposals.csv"
NAME_FORMS_REPORT = REPORTS_DIR / "name_forms.csv"
ADDRESS_REVIEW_REPORT = REPORTS_DIR / "address_review.csv"
CHANGES_REPORT = REPORTS_DIR / "changes.csv"
CHANGES_SUMMARY_REPORT = REPORTS_DIR / "changes_summary.csv"
