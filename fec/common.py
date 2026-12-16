"""Shared helpers: log, settings, paths, files, text, words, columns."""

from __future__ import annotations

import contextlib
import csv
import io
import json
import logging
import math
import os
import re
import sys
import time
from collections.abc import Iterable
from functools import cache
from pathlib import Path
from typing import Any

import pandas as pd

_CONFIGURED = False


class _LevelFormatter(logging.Formatter):
    """Write the level before a warning or an error."""

    def format(self, record: logging.LogRecord) -> str:
        """Return the message, after its level when it warns."""
        message = super().format(record)
        return message if record.levelno < logging.WARNING else f"{record.levelname}: {message}"


def setup_logging() -> None:
    """Send every log message to the console, once."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    if sys.platform == "win32":
        console_stream = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    else:
        console_stream = sys.stdout
    console = logging.StreamHandler(console_stream)
    console.setFormatter(_LevelFormatter("%(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(console)

    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    """Set up logging when needed and return the module logger."""
    if not _CONFIGURED:
        setup_logging()
    return logging.getLogger(name)


logger = get_logger(__name__)

# project root = directory containing .env
PROJECT_ROOT = Path(__file__).resolve().parents[1]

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
            if key and key not in os.environ:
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
CONFIG_DIR = DATA_DIR / "config"
WORDS_CSV = CONFIG_DIR / "words.csv"
CACHE_DIR = DATA_DIR / "cache"
REPORTS_DIR = DATA_DIR / "reports"

RAW_CSV = RAW_DIR / "contributions.csv"
REPLACED_FILINGS_CSV = RAW_DIR / "replaced_filings.csv"

CLEANED_CSV = DATA_DIR / "output" / "contributions_cleaned.csv"
EMPLOYER_OFFICES_CSV = DATA_DIR / "output" / "employer_offices_cleaned.csv"

COMMITTEES_CSV = REFERENCE_DIR / "committees.csv"
EMPLOYER_LOCATIONS_CSV = REFERENCE_DIR / "employer_locations.csv"

SCHEMA_SQL = PROJECT_ROOT / "fec" / "database" / "schema.sql"

OCCUPATIONS_CSV = RULES_DIR / "occupations.csv"

GEOCODE_CACHE_JSON = CACHE_DIR / "geocode_cache.json"
DONOR_KEYS_CSV = CACHE_DIR / "donor_keys.csv"

NEW_OCCUPATIONS_CSV = REPORTS_DIR / "new_occupations.csv"
EMPLOYER_SPELLINGS_CSV = REPORTS_DIR / "employer_spellings.csv"
IDENTITY_PROPOSALS_CSV = REPORTS_DIR / "identity_proposals.csv"
NAME_FORMS_CSV = REPORTS_DIR / "name_forms.csv"
QUALITY_GATES_JSON = REPORTS_DIR / "quality_gates.json"
ADDRESS_REVIEW_CSV = REPORTS_DIR / "address_review.csv"
CHANGES_CSV = REPORTS_DIR / "changes.csv"
CHANGES_SUMMARY_CSV = REPORTS_DIR / "changes_summary.csv"


CLEAR = "[CLEAR]"

# Keep NULL, NA and n/a as text: real names.
NA_VALUES = ["", "#N/A", "#NA", "N/A", "#N/A N/A", "NaN", "nan", "None"]


# Read strings to preserve leading zeros and avoid scientific notation.
ID_DTYPES = {
    "sub_id": "string",
    "transaction_id": "string",
    "committee_id": "string",
    "contributor_zip": "string",
    "fec_contributor_id": "string",
    "fec_image_number": "string",
}


def read_rows(path: Path) -> list[dict]:
    """Read a CSV file into a list of row dicts."""
    with open(path, encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def read_text_csv(path: str | Path | io.BytesIO) -> pd.DataFrame:
    """Read a CSV, keeping every cell as text."""
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def read_pipeline_csv(path: str | Path) -> pd.DataFrame:
    """Read a pipeline CSV, keeping every cell as text."""
    return pd.read_csv(path, dtype=ID_DTYPES, low_memory=False, keep_default_na=False, na_values=NA_VALUES)


# Allow short Windows file locks to clear.
REPLACE_ATTEMPTS = 10

REPLACE_WAIT_SECONDS = 0.5


def replace_file(temp_path: str, path: str) -> None:
    """Replace the target after lock retries; on failure keep it."""
    for attempt in range(REPLACE_ATTEMPTS):
        try:
            os.replace(temp_path, path)
            return
        except PermissionError:
            if attempt + 1 < REPLACE_ATTEMPTS:
                time.sleep(REPLACE_WAIT_SECONDS)
    with contextlib.suppress(OSError):
        os.remove(temp_path)
    raise PermissionError(
        f"{path} is open in another program (Excel, an editor, a viewer or a sync tool); "
        "close it and run the same command again. The file was left as it was."
    )


def write_json_atomic(path: str | Path, data: Any, **dump_options: Any) -> None:
    """Write JSON to a temporary file, then replace the target."""
    path = str(path)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    temp_path = path + ".tmp"
    with open(temp_path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, **dump_options)
    replace_file(temp_path, path)


def write_csv_atomic(df: pd.DataFrame, path: str | Path) -> None:
    """Write a CSV to a temporary file, then replace."""
    path = str(path)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    temp_path = path + ".tmp"
    df.to_csv(temp_path, index=False)
    replace_file(temp_path, path)


# The letter-and-digit words of uppercase text.
WORD_TOKEN_RE = re.compile(r"[A-Z0-9]+")


def upper_single_spaced(value: Any) -> str:
    """Uppercase text with single spaces; '' for a missing value."""
    return " ".join(str(value or "").upper().split())


def only_letters(text: str) -> str:
    """Return only the capital letters of a text."""
    return re.sub(r"[^A-Z]", "", text)


def only_letters_and_digits(text: str) -> str:
    """Return only the capital letters and digits of a text."""
    return re.sub(r"[^A-Z0-9]", "", text)


def initials(text: str) -> str:
    """Return the first letter of each word starting with one."""
    return "".join(word[0] for word in text.split() if word[0].isalpha())


def allowed_slips(length: int) -> int:
    """Return how many slips a word this long may hold."""
    return 2 if length >= 10 else 1


def name_words_without_initials(*parts: Any) -> frozenset[str]:
    """Return the words of a name, without initials."""
    text = " ".join(str(part) for part in parts if isinstance(part, str))
    return frozenset(word for word in re.sub(r"[^A-Z]", " ", text.upper()).split() if len(word) > 1)


def filled_text(values: pd.Series) -> pd.Series:
    """Fill blanks with '' and read every value as text."""
    return values.fillna("").astype(str)


def stripped_text(values: pd.Series) -> pd.Series:
    """Fill blanks with '' and trim spaces."""
    return filled_text(values).str.strip()


def upper_text(values: pd.Series) -> pd.Series:
    """Fill blanks, trim spaces and uppercase text."""
    return stripped_text(values).str.upper()


@cache
def _rows_by_list() -> dict[str, tuple]:
    """Read every row of words.csv, grouped by list."""
    grouped: dict[str, list] = {}
    for row in read_rows(WORDS_CSV):
        grouped.setdefault(row["list"], []).append(row)
    return {name: tuple(rows) for name, rows in grouped.items()}


def word_rows(name: str) -> tuple:
    """Return the rows of one named list."""
    rows = _rows_by_list().get(name)
    if not rows:
        raise KeyError(f"words.csv has no list named {name}")
    return rows


def ordered_words(name: str) -> tuple:
    """Return the words of one named list, in file order."""
    return tuple(row["word"] for row in word_rows(name))


def words(name: str) -> frozenset:
    """Return the words of one named list."""
    return frozenset(ordered_words(name))


def word_map(name: str) -> dict:
    """Map each word of one list to its meaning."""
    found = {}
    for row in word_rows(name):
        if row["word"] in found:
            raise ValueError(f"words.csv list {name} has {row['word']!r} twice: one decision is one row")
        found[row["word"]] = row["means"]
    return found


MISSING_VALUES = words("missing_values")
STATUS_WORDS = words("status_words")
LEGAL_FORMS = tuple(sorted(ordered_words("legal_forms"), key=lambda form: (-len(form), form)))
LEGAL_FORMS_NEVER_WORDS = frozenset(LEGAL_FORMS) - words("legal_forms_also_words")
_KEPT_FORMS = words("legal_forms_kept_in_committee_names")
_WRITTEN = [r"\.?".join(form) if len(form) <= 4 else form for form in LEGAL_FORMS if form not in _KEPT_FORMS]
LEGAL_SUFFIX_RE = re.compile(r",?\s*(?<![A-Z0-9.])(" + "|".join(_WRITTEN) + r")\s*\.?\s*$", re.IGNORECASE)


RULE_SUB_ID_COLUMNS = ("sub_id", "anchor_sub_id", "match_sub_id", "sub_id_a", "sub_id_b")


def rows_of(rows: list[dict], action: str) -> list[dict]:
    """Return the rule rows of one action, in file order."""
    return [row for row in rows if row["action"] == action]


# The cleaned columns, in this order: what clean.py writes.
CLEAN_COLUMNS = (
    "sub_id",
    "transaction_id",
    "two_year_transaction_period",
    "recipient_committee",
    # who the donor is, from donor matching
    "donor_key",
    "identity_status",
    "entity_type",
    "contributor_name",
    "contributor_name_filed",
    "contributor_first_name",
    "contributor_last_name",
    "contributor_street_1",
    "contributor_street_2",
    "contributor_city",
    "contributor_state",
    "contributor_zip",
    "contributor_employer",
    "contributor_occupation",
    "occupation_category",
    "contribution_receipt_date",
    "contribution_receipt_amount",
    "previous_employer",
    "employer_status",
)

ADDRESS_COLUMNS = [
    "contributor_street_1",
    "contributor_street_2",
    "contributor_city",
    "contributor_state",
    "contributor_zip",
]


def confirmed_people(df: pd.DataFrame) -> pd.Series:
    """Mark the filings of people whose identity is confirmed."""
    return df["entity_type"].eq("INDIVIDUAL") & df["identity_status"].eq("confirmed")


DONOR_COORDINATES = ("latitude", "longitude")

LOADED_COLUMNS = (*CLEAN_COLUMNS[:-1], *DONOR_COORDINATES, "employer_status")

# What clean.py writes for each company office.
OFFICE_COLUMNS = ["employer_name", "street_1", "street_2", "city", "state_code", "zip_code", "latitude", "longitude"]


class ContractError(ValueError):
    """A file does not hold the columns its stage reads."""


def check_input(command: str, columns: Iterable[str], expected: Iterable[str] = CLEAN_COLUMNS) -> None:
    """Stop when a column the stage reads is missing."""
    found = set(columns)
    missing = [column for column in expected if column not in found]
    if missing:
        raise ContractError(f"{command} needs columns {', '.join(missing)}; run the steps before it again")


@cache
def read_committees() -> list[dict]:
    """Cache committee rows; empty CSV values become None."""
    rows = read_rows(COMMITTEES_CSV)
    return [{column: (value if value != "" else None) for column, value in row.items()} for row in rows]


def committee_id_to_name() -> dict[str, str]:
    """Map configured FEC committee IDs to their short names."""
    return {
        committee["committee_number"]: committee["committee_short"]
        for committee in read_committees()
        if committee.get("committee_number")
    }


EARTH_RADIUS_KM = 6371.0

_STATES = read_rows(REFERENCE_DIR / "us_states.csv")
US_STATES = frozenset(row["code"] for row in _STATES)
US_TERRITORIES = frozenset(row["code"] for row in _STATES if row["territory"])
# Geocoding bounds: (lat_min, lat_max, lng_min, lng_max) per state.
_BOUNDS = ("lat_min", "lat_max", "lng_min", "lng_max")
US_STATE_BBOX = {row["code"]: tuple(float(row[bound]) for bound in _BOUNDS) for row in _STATES}
FOREIGN_STATE_CODE = ordered_words("foreign_state_code")[0]


def is_abroad(df: pd.DataFrame) -> pd.Series:
    """Mark the filings whose state is ZZ."""
    return upper_text(df["contributor_state"]).eq(FOREIGN_STATE_CODE)


def address_keys(df: pd.DataFrame) -> pd.Series:
    """Return each filing's geocode cache key."""
    address = df[["contributor_street_1", "contributor_city", "contributor_state", "contributor_zip"]]
    return address.fillna("").astype(str).agg("|".join, axis=1)


def employer_names(df: pd.DataFrame) -> list[str]:
    """Return the companies the filings name."""
    return sorted(set(df["contributor_employer"].dropna()) | set(df["previous_employer"].dropna()))


def distance_km(first: tuple[float, float], second: tuple[float, float]) -> float:
    """Return the distance in km between two points."""
    lat1, lng1, lat2, lng2 = (math.radians(value) for value in (*first, *second))
    half = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(half))
