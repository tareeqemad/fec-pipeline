"""Shared by every stage: the log, settings and paths, files, text helpers, the vocabulary, columns and places."""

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
from functools import cache, lru_cache
from pathlib import Path
from typing import Any

import pandas as pd

_CONFIGURED = False


def setup_logging() -> None:
    """Send every message, as written, to the console; set up once."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    # force UTF-8 on Windows: cp1256/cp1252 can't encode some log characters
    if sys.platform == "win32":
        console_stream = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    else:
        console_stream = sys.stdout
    console = logging.StreamHandler(console_stream)
    console.setFormatter(logging.Formatter("%(message)s"))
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
# Built-in spellings and the one vocabulary file; reviewed decisions stay in data/rules.
CONFIG_DIR = DATA_DIR / "config"
WORDS_CSV = CONFIG_DIR / "words.csv"
CACHE_DIR = DATA_DIR / "cache"
REPORTS_DIR = DATA_DIR / "reports"

# Raw FEC data, kept the same as the FEC by pull.py. The second file lists the filings the FEC replaced (an amended
# report) or withdrew, and when.
RAW_CSV = RAW_DIR / "contributions.csv"
REPLACED_FILINGS_CSV = RAW_DIR / "replaced_filings.csv"

CLEANED_CSV = DATA_DIR / "output" / "contributions_cleaned.csv"

# Reference files, added to by hand: the committee list and the company offices.
COMMITTEES_CSV = REFERENCE_DIR / "committees.csv"
EMPLOYER_LOCATIONS_CSV = REFERENCE_DIR / "employer_locations.csv"

SCHEMA_SQL = PROJECT_ROOT / "fec" / "database" / "schema.sql"

# Reviewed decisions, every row with its source: the five files of data/rules, read by fec/rules.py. categorize.py
# adds rows to the occupation table.
OCCUPATIONS_CSV = RULES_DIR / "occupations.csv"

# Kept between runs: map points already looked up, and each matched filing's donor key so keys stay stable.
GEOCODE_CACHE_JSON = CACHE_DIR / "geocode_cache.json"
DONOR_KEYS_CSV = CACHE_DIR / "donor_keys.csv"

# Reports written for a person to read, each by one command: clean.py, categorize.py, geocode.py, changes.py.
NEW_OCCUPATIONS_CSV = REPORTS_DIR / "new_occupations.csv"
EMPLOYER_SPELLINGS_CSV = REPORTS_DIR / "employer_spellings.csv"
IDENTITY_PROPOSALS_CSV = REPORTS_DIR / "identity_proposals.csv"
QUALITY_GATES_JSON = REPORTS_DIR / "quality_gates.json"
ADDRESS_REVIEW_CSV = REPORTS_DIR / "address_review.csv"
CHANGES_CSV = REPORTS_DIR / "changes.csv"
CHANGES_SUMMARY_CSV = REPORTS_DIR / "changes_summary.csv"


# A reviewed cell that empties the value it names, in every file of data/rules.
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
    """Read a CSV file into a list of row dicts; a byte-order mark left by Excel is ignored."""
    with open(path, encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def read_pipeline_csv(path: str | Path) -> pd.DataFrame:
    """Read a pipeline CSV, keeping ID leading zeros and surnames like NULL and NA."""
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
    """Write CSV, without the row numbers, to a temporary file, then replace the target."""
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


def name_words_without_initials(*parts: Any) -> frozenset[str]:
    """Word set of a personal name, ignoring order, punctuation and initials."""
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
    """Every row of words.csv, grouped by list in file order, read once."""
    grouped: dict[str, list] = {}
    for row in read_rows(WORDS_CSV):
        grouped.setdefault(row["list"], []).append(row)
    return {name: tuple(rows) for name, rows in grouped.items()}


def word_rows(name: str) -> tuple:
    """Return the rows of one named list, in file order; a name the file lacks is an error."""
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
    """Map each word of one named list to what it means, in file order; a word written twice stops the run."""
    found = {}
    for row in word_rows(name):
        if row["word"] in found:
            raise ValueError(f"words.csv list {name} has {row['word']!r} twice: one decision is one row")
        found[row["word"]] = row["means"]
    return found


# The legal forms of a company name (LLC, INC, LLP), longest first, so PLLC is read before LLC and APC before PC.
LEGAL_FORMS = tuple(sorted(ordered_words("legal_forms"), key=lambda form: (-len(form), form)))
# A form that is also a word (CO, PA) proves no company when it stands inside a person's name.
LEGAL_FORMS_NEVER_WORDS = frozenset(LEGAL_FORMS) - words("legal_forms_also_words")
# The form at the end of a name, as it may be written: LLC, L.L.C., "ACME, INC.". CO stays on the name: a name
# the FEC cut short often ends in CO (CHAMBER OF CO), and CO is also Colorado.
_WRITTEN = [r"\.?".join(form) if len(form) <= 4 else form for form in LEGAL_FORMS if form != "CO"]
LEGAL_SUFFIX_RE = re.compile(r",?\s*(?<![A-Z0-9.])(" + "|".join(_WRITTEN) + r")\s*\.?\s*$", re.IGNORECASE)


# The columns of data/rules that name a filing by its sub_id. pull.py moves them to the filing the FEC re-issues,
# and the quality checks stop on one that names no filing.
RULE_SUB_ID_COLUMNS = ("sub_id", "anchor_sub_id", "match_sub_id", "sub_id_a", "sub_id_b")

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

# The five boxes of a filed address, in the order standard_address takes and returns them.
ADDRESS_COLUMNS = [
    "contributor_street_1",
    "contributor_street_2",
    "contributor_city",
    "contributor_state",
    "contributor_zip",
]

DONOR_COORDINATES = ("latitude", "longitude")

# What the loader reads: the file after the last stage, where geocode.py writes the map point before the work status.
LOADED_COLUMNS = (*CLEAN_COLUMNS[:-1], *DONOR_COORDINATES, "employer_status")


class ContractError(ValueError):
    """A file does not hold the columns its stage reads."""


def check_input(command: str, columns: Iterable[str], expected: Iterable[str] = CLEAN_COLUMNS) -> None:
    """Stop when a column the stage reads is missing: the file was written by an older stage."""
    found = set(columns)
    missing = [column for column in expected if column not in found]
    if missing:
        raise ContractError(f"{command} needs columns {', '.join(missing)}; run the steps before it again")


@lru_cache(maxsize=1)
def read_committees() -> list[dict]:
    """Cache committee rows; empty CSV values become None."""
    if not COMMITTEES_CSV.exists():
        return []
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

# One table for the states: the database loads its code and name columns, the checks here read the rest.
_STATES = read_rows(REFERENCE_DIR / "us_states.csv")
US_STATES = frozenset(row["code"] for row in _STATES)
US_TERRITORIES = frozenset(row["code"] for row in _STATES if row["territory"])
# Geocoding bounds: (lat_min, lat_max, lng_min, lng_max) per state.
_BOUNDS = ("lat_min", "lat_max", "lng_min", "lng_max")
US_STATE_BBOX = {row["code"]: tuple(float(row[bound]) for bound in _BOUNDS) for row in _STATES}
# The FEC's state code for an address abroad: every foreign filing ends with it, and nothing else does.
FOREIGN_STATE_CODE = ordered_words("foreign_state_code")[0]


def is_abroad(df: pd.DataFrame) -> pd.Series:
    """Mark the filings whose state is the FEC's code for abroad."""
    return upper_text(df["contributor_state"]).eq(FOREIGN_STATE_CODE)


def address_keys(df: pd.DataFrame) -> pd.Series:
    """Return the key the geocode cache uses for each filing: street|city|state|zip."""
    address = df[["contributor_street_1", "contributor_city", "contributor_state", "contributor_zip"]]
    return address.fillna("").astype(str).agg("|".join, axis=1)


def distance_km(first: tuple[float, float], second: tuple[float, float]) -> float:
    """Return the distance in km between two (latitude, longitude) points on the Earth (the haversine formula)."""
    lat1, lng1, lat2, lng2 = (math.radians(value) for value in (*first, *second))
    half = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(half))
