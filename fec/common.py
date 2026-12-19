"""Shared helpers: log, settings, files, text, words, columns."""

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
from collections.abc import Iterable, Iterator
from functools import cache
from pathlib import Path
from typing import Any

import pandas as pd

from fec import paths

_CONFIGURED = False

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
# Allow short Windows file locks to clear.
REPLACE_ATTEMPTS = 10
REPLACE_WAIT_SECONDS = 0.5
# A word this long may hold two slips.
SHORTEST_WORD_WITH_TWO_SLIPS = 10
# A text shorter than this is not read as initials.
SHORTEST_INITIALS = 2
# A legal form this short may be filed dotted (L.L.C.).
LONGEST_DOTTED_LEGAL_FORM = 4
EARTH_RADIUS_KM = 6371.0

# The letter-and-digit words of uppercase text.
WORD_TOKEN_RE = re.compile(r"[A-Z0-9]+")
NOT_A_LETTER_RE = re.compile(r"[^A-Z]")
NOT_A_LETTER_OR_DIGIT_RE = re.compile(r"[^A-Z0-9]")

RULE_SUB_ID_COLUMNS = ("sub_id", "anchor_sub_id", "match_sub_id", "sub_id_a", "sub_id_b")

# The cleaned columns, in this order: what clean.py writes.
CLEANED_COLUMNS = (
    "sub_id",
    "transaction_id",
    "two_year_transaction_period",
    "recipient_committee",
    # who the donor is, from donor matching
    "donor_key",
    "entity_type",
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
ADDRESS_COLUMNS = (
    "contributor_street_1",
    "contributor_street_2",
    "contributor_city",
    "contributor_state",
    "contributor_zip",
)
# A geocode cache key: the address without its unit.
KEY_COLUMNS = ("contributor_street_1", "contributor_city", "contributor_state", "contributor_zip")
POINT_COLUMNS = ("latitude", "longitude")
# What geocode.py writes: the map point after previous_employer.
_POINT_AT = CLEANED_COLUMNS.index("previous_employer") + 1
LOADED_COLUMNS = (*CLEANED_COLUMNS[:_POINT_AT], *POINT_COLUMNS, *CLEANED_COLUMNS[_POINT_AT:])
# An address as the database holds it.
ADDRESS_TABLE_COLUMNS = ("street_1", "street_2", "city", "state_code", "zip_code")
# What clean.py writes for each company office.
OFFICE_COLUMNS = ("employer_name", *ADDRESS_TABLE_COLUMNS, *POINT_COLUMNS)


class _LevelFormatter(logging.Formatter):
    """Write the level before a warning or an error."""

    def format(self, record: logging.LogRecord) -> str:
        """Return the message, after its level when it warns."""
        message = super().format(record)
        return message if record.levelno < logging.WARNING else f"{record.levelname}: {message}"


def set_up_logging() -> None:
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


@contextlib.contextmanager
def stop_on_value_error(logger: logging.Logger) -> Iterator[None]:
    """Log invalid input and exit the command."""
    try:
        yield
    except ValueError as error:
        logger.error("%s", error)
        raise SystemExit(1) from error


def get_logger(name: str) -> logging.Logger:
    """Set up logging once and return the module logger."""
    set_up_logging()
    return logging.getLogger(name)


logger = get_logger(__name__)


def load_env() -> None:
    """Load .env without replacing existing environment variables."""
    path = paths.ENV_FILE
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
        logger.error("The setting %s is not set: add it to .env or export it.", key)
        raise SystemExit(1)
    return value


def read_rows(path: Path) -> list[dict]:
    """Read a CSV file into a list of row dicts."""
    with open(path, encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def read_text_csv(path: str | Path | io.BytesIO) -> pd.DataFrame:
    """Read a CSV: every cell text, a blank cell ''."""
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def read_pipeline_csv(path: str | Path) -> pd.DataFrame:
    """Read a filings CSV: IDs text, blanks missing, numbers parsed."""
    return pd.read_csv(path, dtype=ID_DTYPES, low_memory=False, keep_default_na=False, na_values=NA_VALUES)


def replace_file(temp_path: str | Path, path: str | Path) -> None:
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
    logger.error(
        "%s is open in another program (Excel, an editor, a viewer or a sync tool); "
        "close it and run the same command again. The file was left as it was.",
        path,
    )
    raise SystemExit(1)


def _prepare_temporary_path(path: str | Path) -> Path:
    """Create the directory and name the temporary file."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    return target.with_name(target.name + ".tmp")


def write_json_atomic(path: str | Path, data: Any, **dump_options: Any) -> None:
    """Write JSON to a temporary file, then replace the target."""
    temp_path = _prepare_temporary_path(path)
    with open(temp_path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, **dump_options)
    replace_file(temp_path, path)


def write_csv_atomic(df: pd.DataFrame, path: str | Path) -> None:
    """Write a CSV to a temporary file, then replace."""
    temp_path = _prepare_temporary_path(path)
    df.to_csv(temp_path, index=False, lineterminator="\n")
    replace_file(temp_path, path)


def write_rows_atomic(path: Path, columns: list[str], rows: list[dict]) -> None:
    """Write CSV rows to a temporary file, then replace."""
    temporary = _prepare_temporary_path(path)
    with open(temporary, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    replace_file(temporary, path)


def uppercase_text(value: Any) -> str:
    """Uppercase text with single spaces; '' for a missing value."""
    return " ".join(str(value or "").upper().split())


def keep_letters(text: str) -> str:
    """Return only the capital letters of a text."""
    return NOT_A_LETTER_RE.sub("", text)


def keep_letters_and_digits(text: str) -> str:
    """Return only the capital letters and digits of a text."""
    return NOT_A_LETTER_OR_DIGIT_RE.sub("", text)


def get_initials(text: str) -> str:
    """Return the first letter of each word starting with one."""
    return "".join(word[0] for word in text.split() if word[0].isalpha())


def count_allowed_slips(length: int) -> int:
    """Return how many slips a word this long may hold."""
    return 2 if length >= SHORTEST_WORD_WITH_TWO_SLIPS else 1


def get_name_words_without_initials(*parts: Any) -> frozenset[str]:
    """Return the words of a name, without initials."""
    text = " ".join(str(part) for part in parts if isinstance(part, str))
    return frozenset(word for word in NOT_A_LETTER_RE.sub(" ", text.upper()).split() if len(word) > 1)


def fill_text(values: pd.Series) -> pd.Series:
    """Fill blanks with '' and read every value as text."""
    return values.fillna("").astype(str)


def strip_text(values: pd.Series) -> pd.Series:
    """Fill blanks with '' and trim spaces."""
    return fill_text(values).str.strip()


def uppercase_series(values: pd.Series) -> pd.Series:
    """Fill blanks, trim spaces and uppercase text."""
    return strip_text(values).str.upper()


@cache
def _read_words_by_list() -> dict[str, tuple]:
    """Read every row of words.csv, grouped by list."""
    grouped: dict[str, list] = {}
    for row in read_rows(paths.WORDS):
        grouped.setdefault(row["list"], []).append(row)
    return {name: tuple(rows) for name, rows in grouped.items()}


def get_word_rows(name: str) -> tuple:
    """Return the rows of one named list."""
    rows = _read_words_by_list().get(name)
    if not rows:
        logger.error("words.csv has no list named %s", name)
        raise SystemExit(1)
    return rows


def get_ordered_words(name: str) -> tuple:
    """Return the words of one named list, in file order."""
    return tuple(row["word"] for row in get_word_rows(name))


def get_words(name: str) -> frozenset:
    """Return the words of one named list."""
    return frozenset(get_ordered_words(name))


def get_word_map(name: str) -> dict:
    """Map each word of one list to its meaning."""
    found = {}
    for row in get_word_rows(name):
        if row["word"] in found:
            logger.error("words.csv list %s has %r twice: one decision is one row", name, row["word"])
            raise SystemExit(1)
        found[row["word"]] = row["means"]
    return found


def _build_legal_suffix_re(legal_forms: tuple[str, ...]) -> re.Pattern:
    """Return the pattern of a legal form ending a name."""
    kept = get_words("legal_forms_kept_in_committee_names")
    written = [
        r"\.?".join(form) if len(form) <= LONGEST_DOTTED_LEGAL_FORM else form
        for form in legal_forms
        if form not in kept
    ]
    return re.compile(r",?\s*(?<![A-Z0-9.])(" + "|".join(written) + r")\s*\.?\s*$", re.IGNORECASE)


MISSING_VALUES = get_words("missing_values")
STATUS_WORDS = get_words("status_words")
LEGAL_FORMS = tuple(sorted(get_ordered_words("legal_forms"), key=lambda form: (-len(form), form)))
LEGAL_SUFFIX_RE = _build_legal_suffix_re(LEGAL_FORMS)
FOREIGN_STATE_CODE = get_ordered_words("foreign_state_code")[0]
# A street number's ordinal ending, as a pattern: 78TH, 1ST.
ORDINAL_ENDING = "(?:" + "|".join(sorted(set(get_word_map("address_ordinal_ending").values()))) + ")"

_STATES = read_rows(paths.STATES)
US_STATES = frozenset(row["code"] for row in _STATES)
US_TERRITORIES = frozenset(row["code"] for row in _STATES if row["territory"])
# Geocoding bounds: (lat_min, lat_max, lng_min, lng_max) per state.
_BOUNDS = ("lat_min", "lat_max", "lng_min", "lng_max")
US_STATE_BBOX = {row["code"]: tuple(float(row[bound]) for bound in _BOUNDS) for row in _STATES}


def select_action_rows(rows: list[dict], action: str) -> list[dict]:
    """Return the rule rows of one action, in file order."""
    return [row for row in rows if row["action"] == action]


def find_confirmed_people(df: pd.DataFrame) -> pd.Series:
    """Mark the filings of people whose identity is confirmed."""
    return df["entity_type"].eq("INDIVIDUAL") & df["identity_status"].eq("confirmed")


def map_donor_keys(filings: pd.DataFrame) -> dict[str, str]:
    """Map each filing's sub_id to its donor key."""
    return dict(zip(filings["sub_id"], filings["donor_key"], strict=True))


def show_names(df: pd.DataFrame) -> pd.Series:
    """Return each filing's name as LAST, FIRST, or LAST alone."""
    first, last = fill_text(df["contributor_first_name"]), fill_text(df["contributor_last_name"])
    return last.where(first.eq(""), last + ", " + first)


def get_elapsed_text(start: float) -> str:
    """Return the minutes and seconds since start."""
    minutes, seconds = divmod(round(time.perf_counter() - start), 60)
    return f"{minutes}m {seconds:02d}s"


def check_input(command: str, columns: Iterable[str], expected: Iterable[str] = CLEANED_COLUMNS) -> None:
    """Stop the command when a column it reads is missing."""
    found = set(columns)
    missing = [column for column in expected if column not in found]
    if missing:
        logger.error("%s needs columns %s; run the steps before it again", command, ", ".join(missing))
        raise SystemExit(1)


@cache
def read_committees() -> list[dict]:
    """Cache committee rows; empty CSV values become None."""
    rows = read_rows(paths.COMMITTEES)
    return [{column: (value if value != "" else None) for column, value in row.items()} for row in rows]


def read_committee_short_names() -> set[str]:
    """Return the short names of the configured committees."""
    return {committee["committee_short"] for committee in read_committees() if committee["committee_short"]}


def map_committee_names() -> dict[str, str]:
    """Map configured FEC committee IDs to their short names."""
    return {
        committee["committee_number"]: committee["committee_short"]
        for committee in read_committees()
        if committee["committee_number"]
    }


def is_abroad(df: pd.DataFrame) -> pd.Series:
    """Mark the filings whose state is ZZ."""
    return uppercase_series(df["contributor_state"]).eq(FOREIGN_STATE_CODE)


def join_address_key(street: str, city: str, state: str, zipcode: str) -> str:
    """Return the geocode cache key of one address."""
    return "|".join((street, city, state, zipcode))


def split_address_key(key: str) -> tuple[str, str, str, str]:
    """Return the street, city, state and ZIP of a key."""
    street, city, state, zipcode = key.split("|")
    return street, city, state, zipcode


def make_address_keys(df: pd.DataFrame) -> pd.Series:
    """Return each filing's geocode cache key."""
    address = df[list(KEY_COLUMNS)].fillna("")
    return pd.Series([join_address_key(*parts) for parts in address.itertuples(index=False)], index=df.index)


def get_employer_names(df: pd.DataFrame) -> list[str]:
    """Return the companies the filings name."""
    return sorted(set(df["contributor_employer"].dropna()) | set(df["previous_employer"].dropna()))


def measure_distance_km(first: tuple[float, float], second: tuple[float, float]) -> float:
    """Return the distance in km between two points."""
    lat1, lng1, lat2, lng2 = (math.radians(value) for value in (*first, *second))
    half = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(half))


class UnionFind:
    """Track connected items and the items of each group."""

    def __init__(self) -> None:
        """Start with no items."""
        self.parent = {}
        self.rank = {}
        self.members = {}

    def find(self, item: str) -> str:
        """Return the root of an item's group."""
        if item not in self.parent:
            self.parent[item] = item
            self.rank[item] = 0
            self.members[item] = {item}
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def join(self, item_a: str, item_b: str) -> bool:
        """Join two items' groups; False if already one."""
        root_a, root_b = self.find(item_a), self.find(item_b)
        if root_a == root_b:
            return False
        if self.rank[root_a] < self.rank[root_b]:
            root_a, root_b = root_b, root_a
        self.parent[root_b] = root_a
        self.members[root_a] |= self.members.pop(root_b)
        if self.rank[root_a] == self.rank[root_b]:
            self.rank[root_a] += 1
        return True
