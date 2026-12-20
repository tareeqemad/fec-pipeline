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


# Write the level before a warning or an error.
class _LevelFormatter(logging.Formatter):
    # Return the message, after its level when it warns.
    def format(self, record: logging.LogRecord) -> str:
        message = super().format(record)
        return message if record.levelno < logging.WARNING else f"{record.levelname}: {message}"


# Send every log message to the console, once.
def set_up_logging() -> None:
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


# Log invalid input and exit the command.
@contextlib.contextmanager
def stop_on_value_error(logger: logging.Logger) -> Iterator[None]:
    try:
        yield
    except ValueError as error:
        logger.error("%s", error)
        raise SystemExit(1) from error


# Set up logging once and return the module logger.
def get_logger(name: str) -> logging.Logger:
    set_up_logging()
    return logging.getLogger(name)


logger = get_logger(__name__)


# Load .env without replacing existing environment variables.
def read_env_file() -> None:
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


# Read a setting and report missing required values.
def get_env(key: str, default: str | None = None, required: bool = False) -> str | None:
    value = os.environ.get(key, default)
    if required and not value:
        logger.error("The setting %s is not set: add it to .env or export it.", key)
        raise SystemExit(1)
    return value


# Read a CSV file into a list of row dicts.
def read_rows(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


# Read a CSV: every cell text, a blank cell ''.
def read_text_csv(path: str | Path | io.BytesIO) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False)


# Read a filings CSV: IDs text, blanks missing, numbers parsed.
def read_pipeline_csv(path: str | Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=ID_DTYPES, low_memory=False, keep_default_na=False, na_values=NA_VALUES)


# Replace the target after lock retries; on failure keep it.
def replace_file(temp_path: str | Path, path: str | Path) -> None:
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


# Create the directory and name the temporary file.
def _prepare_temporary_path(path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    return target.with_name(target.name + ".tmp")


# Write UTF-8 JSON to a temporary file, then replace.
def write_json_atomic(path: str | Path, data: Any) -> None:
    temp_path = _prepare_temporary_path(path)
    with open(temp_path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False)
    replace_file(temp_path, path)


# Write a CSV to a temporary file, then replace.
def write_csv_atomic(df: pd.DataFrame, path: str | Path) -> None:
    temp_path = _prepare_temporary_path(path)
    df.to_csv(temp_path, index=False, lineterminator="\n")
    replace_file(temp_path, path)


# Write CSV rows to a temporary file, then replace.
def write_rows_atomic(path: Path, columns: list[str], rows: list[dict]) -> None:
    temporary = _prepare_temporary_path(path)
    with open(temporary, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    replace_file(temporary, path)


# Uppercase text with single spaces; '' for a missing value.
def uppercase_text(value: Any) -> str:
    return " ".join(str(value or "").upper().split())


# Return only the capital letters of a text.
def keep_letters(text: str) -> str:
    return NOT_A_LETTER_RE.sub("", text)


# Return only the capital letters and digits of a text.
def keep_letters_and_digits(text: str) -> str:
    return NOT_A_LETTER_OR_DIGIT_RE.sub("", text)


# Return the first letter of each word starting with one.
def get_initials(text: str) -> str:
    return "".join(word[0] for word in text.split() if word[0].isalpha())


# Return the words of a name, without initials.
def get_full_words(*parts: Any) -> frozenset[str]:
    text = " ".join(str(part) for part in parts if isinstance(part, str))
    return frozenset(word for word in NOT_A_LETTER_RE.sub(" ", text.upper()).split() if len(word) > 1)


# Fill blanks with '' and read every value as text.
def fill_text(values: pd.Series) -> pd.Series:
    return values.fillna("").astype(str)


# Fill blanks with '' and trim spaces.
def strip_text(values: pd.Series) -> pd.Series:
    return fill_text(values).str.strip()


# Fill blanks, trim spaces and uppercase text.
def uppercase_series(values: pd.Series) -> pd.Series:
    return strip_text(values).str.upper()


# Read every row of words.csv, grouped by list.
@cache
def _read_words_by_list() -> dict[str, tuple]:
    grouped: dict[str, list] = {}
    for row in read_rows(paths.WORDS):
        grouped.setdefault(row["list"], []).append(row)
    return {name: tuple(rows) for name, rows in grouped.items()}


# Return the rows of one named list.
def get_word_rows(name: str) -> tuple:
    rows = _read_words_by_list().get(name)
    if not rows:
        logger.error("words.csv has no list named %s", name)
        raise SystemExit(1)
    return rows


# Return the words of one named list, in file order.
def get_ordered_words(name: str) -> tuple:
    return tuple(row["word"] for row in get_word_rows(name))


# Return the words of one named list.
def get_words(name: str) -> frozenset:
    return frozenset(get_ordered_words(name))


# Map each word of one list to its meaning.
def get_word_map(name: str) -> dict:
    found = {}
    for row in get_word_rows(name):
        if row["word"] in found:
            logger.error("words.csv list %s has %r twice: one decision is one row", name, row["word"])
            raise SystemExit(1)
        found[row["word"]] = row["means"]
    return found


# Return the pattern of a legal form ending a name.
def _build_legal_suffix_re(legal_forms: tuple[str, ...]) -> re.Pattern:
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
ABROAD_STATE_CODE = get_ordered_words("foreign_state_code")[0]
# A street number's ordinal ending, as a pattern: 78TH, 1ST.
ORDINAL_ENDING = "(?:" + "|".join(sorted(set(get_word_map("address_ordinal_ending").values()))) + ")"

_STATES = read_rows(paths.STATES)
US_STATES = frozenset(row["code"] for row in _STATES)
US_TERRITORIES = frozenset(row["code"] for row in _STATES if row["territory"])
# Geocoding bounds: (lat_min, lat_max, lng_min, lng_max) per state.
_BOUNDS = ("lat_min", "lat_max", "lng_min", "lng_max")
US_STATE_BBOX = {row["code"]: tuple(float(row[bound]) for bound in _BOUNDS) for row in _STATES}


# Return the rule rows of one action, in file order.
def select_action_rows(rows: list[dict], action: str) -> list[dict]:
    return [row for row in rows if row["action"] == action]


# Mark the filings of people whose identity is confirmed.
def find_confirmed_people(df: pd.DataFrame) -> pd.Series:
    return df["entity_type"].eq("INDIVIDUAL") & df["identity_status"].eq("confirmed")


# Map each filing's sub_id to its donor key.
def map_donor_keys(filings: pd.DataFrame) -> dict[str, str]:
    return dict(zip(filings["sub_id"], filings["donor_key"], strict=True))


# Return each filing's name as LAST, FIRST, or LAST alone.
def show_names(df: pd.DataFrame) -> pd.Series:
    first, last = fill_text(df["contributor_first_name"]), fill_text(df["contributor_last_name"])
    return last.where(first.eq(""), last + ", " + first)


# Return the minutes and seconds since start.
def get_elapsed_text(start: float) -> str:
    minutes, seconds = divmod(round(time.perf_counter() - start), 60)
    return f"{minutes}m {seconds:02d}s"


# Stop the command when a column it reads is missing.
def check_input(command: str, columns: Iterable[str], expected: Iterable[str] = CLEANED_COLUMNS) -> None:
    found = set(columns)
    missing = [column for column in expected if column not in found]
    if missing:
        logger.error("%s needs columns %s; run the steps before it again", command, ", ".join(missing))
        raise SystemExit(1)


# Cache committee rows; empty CSV values become None.
@cache
def read_committees() -> list[dict]:
    rows = read_rows(paths.COMMITTEES)
    return [{column: (value if value != "" else None) for column, value in row.items()} for row in rows]


# Return the short names of the configured committees.
def read_committee_short_names() -> set[str]:
    return {committee["committee_short"] for committee in read_committees() if committee["committee_short"]}


# Map configured FEC committee IDs to their short names.
def map_committee_names() -> dict[str, str]:
    return {
        committee["committee_number"]: committee["committee_short"]
        for committee in read_committees()
        if committee["committee_number"]
    }


# Mark the filings whose state is ZZ.
def is_abroad(df: pd.DataFrame) -> pd.Series:
    return uppercase_series(df["contributor_state"]).eq(ABROAD_STATE_CODE)


# Return the geocode cache key of one address.
def join_address_key(street: str, city: str, state: str, zipcode: str) -> str:
    return "|".join((street, city, state, zipcode))


# Return the street, city, state and ZIP of a key.
def split_address_key(key: str) -> tuple[str, str, str, str]:
    street, city, state, zipcode = key.split("|")
    return street, city, state, zipcode


# Return each filing's geocode cache key.
def make_address_keys(df: pd.DataFrame) -> pd.Series:
    address = df[list(KEY_COLUMNS)].fillna("")
    return pd.Series([join_address_key(*parts) for parts in address.itertuples(index=False)], index=df.index)


# Return the companies the filings name.
def get_employer_names(df: pd.DataFrame) -> list[str]:
    return sorted(set(df["contributor_employer"].dropna()) | set(df["previous_employer"].dropna()))


# Return the distance in km between two points.
def measure_distance_km(first: tuple[float, float], second: tuple[float, float]) -> float:
    lat1, lng1, lat2, lng2 = (math.radians(value) for value in (*first, *second))
    half = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(half))


# Track connected items and the items of each group.
class UnionFind:
    # Start with no items.
    def __init__(self) -> None:
        self.parent = {}
        self.rank = {}
        self.members = {}

    # Return the root of an item's group.
    def find(self, item: str) -> str:
        if item not in self.parent:
            self.parent[item] = item
            self.rank[item] = 0
            self.members[item] = {item}
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    # Join two items' groups.
    def join(self, item_a: str, item_b: str) -> None:
        root_a, root_b = self.find(item_a), self.find(item_b)
        if root_a == root_b:
            return
        if self.rank[root_a] < self.rank[root_b]:
            root_a, root_b = root_b, root_a
        self.parent[root_b] = root_a
        self.members[root_a] |= self.members.pop(root_b)
        if self.rank[root_a] == self.rank[root_b]:
            self.rank[root_a] += 1
