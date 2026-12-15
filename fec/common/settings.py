"""Environment settings, database connection and project paths."""

import os
from pathlib import Path

from fec.common.log import get_logger

logger = get_logger(__name__)

# project root = directory containing .env
PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATABASE_OWNER = "fec_owner"

DATABASE_READER = "fec_app"


def load_env() -> None:
    """Load .env without replacing existing environment variables."""
    path = PROJECT_ROOT / ".env"
    if not path.exists():
        logger.warning(".env not found at %s - using environment variables only", path)
        return

    with open(path) as handle:
        for line in handle:
            setting = line.strip()
            if not setting or setting.startswith("#") or "=" not in setting:
                continue
            key, _, value = setting.partition("=")
            key = key.strip()
            value = value.strip().strip("'\"")
            if key and key not in os.environ:  # don't override existing env vars
                os.environ[key] = value


def get_env(key: str, default: str | None = None, required: bool = False) -> str | None:
    """Read a setting and report missing required values."""
    value = os.environ.get(key, default)
    if required and not value:
        raise OSError(f"Required environment variable {key} is not set. Add it to .env or export it.")
    return value


def get_db_config() -> dict:
    """Build PostgreSQL connection settings from the environment."""
    return {
        "host": get_env("PG_HOST", "localhost"),
        "port": int(get_env("PG_PORT", "5432")),
        "dbname": get_env("PG_DBNAME", "fec_db"),
        "user": get_env("PG_USER", required=True),
        "password": get_env("PG_PASSWORD", required=True),
    }


# Project data folders.
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
RULES_DIR = DATA_DIR / "rules"
REFERENCE_DIR = DATA_DIR / "reference"
CACHE_DIR = DATA_DIR / "cache"
REPORTS_DIR = DATA_DIR / "reports"

# Raw FEC data, kept the same as the FEC by pull.py. The second file holds FEC's own entity type and id per sub_id;
# the third lists the filings the FEC replaced (an amended report) or withdrew, and when.
RAW_CSV = RAW_DIR / "contributions.csv"
FEC_SOURCE_CSV = RAW_DIR / "fec_source_fields.csv"
REPLACED_FILINGS_CSV = RAW_DIR / "replaced_filings.csv"

CLEANED_CSV = DATA_DIR / "output" / "contributions_cleaned.csv"

# The Census Bureau's name tables: how many people in the country carry a name.
CENSUS_FIRST_NAMES_CSV = REFERENCE_DIR / "census_first_names.csv"
CENSUS_SURNAMES_CSV = REFERENCE_DIR / "census_surnames.csv"

# Reference files, added to by hand: the committee list and the company offices.
COMMITTEES_CSV = REFERENCE_DIR / "committees.csv"
EMPLOYER_LOCATIONS_CSV = REFERENCE_DIR / "employer_locations.csv"

SCHEMA_SQL = PROJECT_ROOT / "fec" / "database" / "schema.sql"

# Reviewed decisions, every row with its source.
EMPLOYER_NAME_RULES_CSV = RULES_DIR / "employer_name_rules.csv"
CONTRIBUTOR_NAME_RULES_CSV = RULES_DIR / "contributor_name_rules.csv"
ADDRESS_RULES_CSV = RULES_DIR / "address_rules.csv"
ADDRESSES_LEFT_AS_FILED_CSV = RULES_DIR / "addresses_left_as_filed.csv"
FILING_CORRECTIONS_CSV = RULES_DIR / "filing_corrections.csv"
PREVIOUS_EMPLOYERS_CSV = RULES_DIR / "previous_employers.csv"
OCCUPATION_CATEGORIES_CSV = RULES_DIR / "occupation_categories.csv"
ENTITY_OVERRIDES_CSV = RULES_DIR / "entity_overrides.csv"
FOREIGN_FILINGS_CSV = RULES_DIR / "foreign_filings.csv"

# Kept between runs: map points already looked up, and each matched filing's donor key so keys stay stable.
GEOCODE_CACHE_JSON = CACHE_DIR / "geocode_cache.json"
DONOR_KEYS_CSV = CACHE_DIR / "donor_keys.csv"

# Reports written for a person to read, each by one command: clean.py, categorize.py, geocode.py, changes.py.
NEW_OCCUPATIONS_CSV = REPORTS_DIR / "new_occupations.csv"
EMPLOYER_SPELLINGS_CSV = REPORTS_DIR / "employer_spellings.csv"
IDENTITY_PROPOSALS_CSV = REPORTS_DIR / "identity_proposals.csv"
QUALITY_GATES_JSON = REPORTS_DIR / "quality_gates.json"
CATEGORIZED_OCCUPATIONS_CSV = REPORTS_DIR / "categorized_occupations.csv"
ADDRESS_REVIEW_CSV = REPORTS_DIR / "address_review.csv"
HOUSE_SPELLINGS_CSV = REPORTS_DIR / "house_spellings.csv"
CHANGES_CSV = REPORTS_DIR / "changes.csv"
CHANGES_SUMMARY_CSV = REPORTS_DIR / "changes_summary.csv"
