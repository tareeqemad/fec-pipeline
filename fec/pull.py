"""Pull one committee's Schedule A contributions from the FEC API, so the raw file matches the FEC.

Run: python pull.py C00797670 --period 2026

Steps, in order (main -> pull_committee):
    1. saved_ids           the filing IDs of this committee and period already in data/raw/contributions.csv,
                           after checking that the file has the columns a pulled row has
    2. fetch_page          every page of the period, following the FEC's cursor; one retry rule for every
                           temporary failure
    3. raw_row             each filing not saved yet, appended through the csv module, page by page
    4. drop_replaced       after a complete scan, the saved filings the FEC no longer lists: an amended report
                           replaced them (same transaction_id, new sub_id) or the committee withdrew them. They are
                           listed in replaced_filings.csv, and the rows of data/rules and the donor key cache that
                           name an old sub_id name its successor.
"""

import argparse
import csv
import math
import os
from collections.abc import Iterator
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from time import monotonic, sleep

import requests
from tqdm import tqdm

from fec.common.columns import RULE_SUB_ID_COLUMNS
from fec.common.committees import committee_id_to_name
from fec.common.files import read_rows, replace_file
from fec.common.log import get_logger
from fec.common.settings import DONOR_KEYS_CSV, RAW_CSV, REPLACED_FILINGS_CSV, RULES_DIR, load_env
from fec.rules import rule_paths

logger = get_logger(__name__)

BASE_URL = "https://api.open.fec.gov/v1/schedules/schedule_a/"
PER_PAGE = 100
# Waiting for the FEC: an answer that asks to wait (429, OVER_RATE_LIMIT, a temporary server error) or no answer.
TEMPORARY_STATUSES = {429, 500, 502, 503, 504}
LONGEST_RETRY_DELAY = 120.0  # seconds, when the server gives no Retry-After
MAX_TOTAL_WAIT = 65 * 60  # seconds of waiting for one page before giving up: the hourly rate limit clears in this
_last_request = float("-inf")  # when the last request started

# The filed fields, saved under the API's names, apart by spaces.
RAW_FIELDS = [
    "sub_id",
    "transaction_id",
    "two_year_transaction_period",
    "committee_id",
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
    "is_individual",
    "contribution_receipt_date",
    "contribution_receipt_amount",
]
# FEC fields saved under a column name of their own, after the filed ones: the column, and the API field it holds.
# Filings pulled before 2026-09 have them empty. The filing page: https://docquery.fec.gov/cgi-bin/fecimg/?<image>
SOURCE_FIELDS = {
    "fec_entity_type": "entity_type",
    "fec_contributor_id": "contributor_id",
    "fec_image_number": "image_number",
}
FIELDS = RAW_FIELDS + list(SOURCE_FIELDS.values())  # what the API is asked for
COLUMNS = RAW_FIELDS + list(SOURCE_FIELDS)  # the columns of contributions.csv


class PullError(RuntimeError):
    """A pull cannot continue safely."""


def _retry_delay(attempt: int, response: requests.Response | None) -> float:
    # The server's Retry-After when it sent a readable one, else 1s, 2s, 4s ... up to the longest delay. Never under
    # 1s, so the waits always grow toward MAX_TOTAL_WAIT (a Retry-After of 0 would otherwise ask for ever).
    try:
        return max(1.0, float(response.headers.get("Retry-After")))
    except (AttributeError, TypeError, ValueError):
        return min(LONGEST_RETRY_DELAY, 2 ** (attempt - 1))


def _read_answer(response: requests.Response, api_key: str) -> dict:
    if response.status_code == 403:
        raise PullError("FEC API key is invalid or expired")
    if response.status_code == 404:
        raise PullError("FEC endpoint or committee was not found")
    try:
        response.raise_for_status()
        return response.json()
    except requests.exceptions.JSONDecodeError as error:
        raise PullError("FEC API returned invalid JSON") from error
    except requests.exceptions.HTTPError as error:
        # The error text holds the request URL, and the URL holds the key.
        raise PullError(str(error).replace(api_key, "***")) from error


def fetch_page(session: requests.Session, params: dict, seconds_between_requests: float) -> dict:
    """Fetch one page; on a temporary failure wait and ask again, until the waits pass MAX_TOTAL_WAIT."""
    global _last_request
    attempt, waited = 0, 0.0
    while True:
        # Every request, a retry too, starts the asked time after the one before.
        wait = _last_request + seconds_between_requests - monotonic()
        if wait > 0:
            sleep(wait)
        _last_request = monotonic()
        response = None
        try:
            response = session.get(BASE_URL, params=params, timeout=(10, 180))
            failure = f"HTTP {response.status_code}"
            if "OVER_RATE_LIMIT" in response.text:
                failure = "FEC rate limit"
            elif response.status_code not in TEMPORARY_STATUSES:
                return _read_answer(response, params["api_key"])
        except requests.exceptions.RequestException as error:
            failure = type(error).__name__
        attempt += 1
        delay = _retry_delay(attempt, response)
        if waited + delay > MAX_TOTAL_WAIT:
            raise PullError(f"{failure}: the FEC did not answer after {waited / 60:.0f} minutes of waiting")
        waited += delay
        logger.warning("%s; retrying in %.1fs (waited %.1f min)", failure, delay, waited / 60)
        sleep(delay)


def iter_pages(session: requests.Session, params: dict, seconds_between_requests: float) -> Iterator[dict]:
    """Yield every page of one query, following the FEC's cursor until no results or cursor remain."""
    params = dict(params)
    while True:
        page = fetch_page(session, params, seconds_between_requests)
        yield page
        cursor = (page.get("pagination") or {}).get("last_indexes")
        if not page.get("results") or not cursor:
            return
        params["last_contribution_receipt_date"] = cursor.get("last_contribution_receipt_date")
        params["last_index"] = cursor.get("last_index")


def raw_row(sub_id: str, result: dict) -> dict:
    """Build the raw row of one filing: the date without its time, a checked amount, the FEC's source fields."""
    row = {field: result.get(field) for field in RAW_FIELDS}
    row["sub_id"] = sub_id
    filed_date = str(result.get("contribution_receipt_date") or "")
    row["contribution_receipt_date"] = filed_date[:10] if filed_date.strip() else None
    amount = result.get("contribution_receipt_amount")
    try:
        row["contribution_receipt_amount"] = Decimal(str(amount).strip())
    except InvalidOperation:
        row["contribution_receipt_amount"] = Decimal("NaN")
    if not row["contribution_receipt_amount"].is_finite():
        raise ValueError(f"Invalid contribution_receipt_amount for sub_id {sub_id}: {amount!r}")
    for column, field in SOURCE_FIELDS.items():
        row[column] = str(result.get(field) or "").strip().upper()
    return row


def saved_ids(csv_path: Path, committee_id: str, period: int) -> set[str]:
    """Return the filing IDs saved for this committee and period; stop when the file has other columns."""
    if not csv_path.exists() or csv_path.stat().st_size == 0:
        return set()
    with open(csv_path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != COLUMNS:
            raise PullError(f"{csv_path} has other columns than a pulled row: {', '.join(reader.fieldnames or [])}")
        return {
            row["sub_id"]
            for row in reader
            if row["committee_id"] == committee_id and row["two_year_transaction_period"] == str(period)
        }


def _write_rows(path: Path, columns: list[str], rows: list[dict]) -> None:
    """Write the whole file beside the old one, then put it in its place in one step."""
    temporary = path.with_name(path.name + ".tmp")
    with open(temporary, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    replace_file(str(temporary), str(path))


def _move_anchors(new_id_of: dict[str, str]) -> None:
    """Point the rows of data/rules and the donor key cache at the filing that replaced the one they named.

    Only the columns that name a filing change. A source or a note keeps the sub_id that was read:
    replaced_filings.csv says which filing took its place.
    """
    for path in [*rule_paths(RULES_DIR), DONOR_KEYS_CSV]:
        if not path.exists():
            continue
        rows = read_rows(path)
        moved = [(row, column) for row in rows for column in RULE_SUB_ID_COLUMNS if row.get(column, "") in new_id_of]
        for row, column in moved:
            row[column] = new_id_of[row[column]]
        if moved:
            _write_rows(path, list(rows[0]), rows)


def drop_replaced(committee_id: str, period: int, current_ids: set[str]) -> None:
    """Make this period's saved filings the ones the FEC lists now; record what left and move the anchors along.

    An amended report keeps each contribution's transaction_id and gives it a new sub_id; a filing with no
    successor was withdrawn. The record of what left is written first and the raw file last, so a run that stops
    half way leaves the raw file as it was and can be run again.
    """
    saved = read_rows(RAW_CSV)
    in_period = [
        row for row in saved if (row["committee_id"], row["two_year_transaction_period"]) == (committee_id, str(period))
    ]
    successor = {row["transaction_id"]: row["sub_id"] for row in in_period if row["sub_id"] in current_ids}
    gone = [row for row in in_period if row["sub_id"] not in current_ids]
    if not gone:
        return
    new_id_of = {row["sub_id"]: successor.get(row["transaction_id"], "") for row in gone}

    is_new = not REPLACED_FILINGS_CSV.exists() or REPLACED_FILINGS_CSV.stat().st_size == 0
    with open(REPLACED_FILINGS_CSV, "a", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        if is_new:
            writer.writerow(["old_sub_id", "new_sub_id", "committee_id", "period", "transaction_id", "replaced_on"])
        for row in gone:
            old = row["sub_id"]
            writer.writerow(
                [old, new_id_of[old], committee_id, period, row["transaction_id"], date.today().isoformat()]
            )
    _move_anchors({old: new for old, new in new_id_of.items() if new})
    _write_rows(RAW_CSV, COLUMNS, [row for row in saved if row["sub_id"] not in new_id_of])
    withdrawn = sum(1 for new in new_id_of.values() if not new)
    logger.info("[REPLACED] %s filings the FEC re-issued, %s it no longer lists", len(gone) - withdrawn, withdrawn)


def pull_committee(committee_id: str, period: int) -> None:
    """Scan the full period, append the filings not saved yet, then drop the ones the FEC no longer lists."""
    api_key = os.getenv("FEC_API_KEY")
    if not api_key:
        raise PullError("missing env FEC_API_KEY - check .env file")
    RAW_CSV.parent.mkdir(parents=True, exist_ok=True)
    known = saved_ids(RAW_CSV, committee_id, period)
    logger.info("[SCAN] period %s; skipping %s saved sub_id values", period, f"{len(known):,}")

    params = {
        "api_key": api_key,
        "committee_id": committee_id,
        "two_year_transaction_period": period,
        "sort": "-contribution_receipt_date",
        "per_page": PER_PAGE,
        "fields": ",".join(FIELDS),
    }
    session = requests.Session()
    session.headers.update({"User-Agent": "fec-pull/1.0", "Accept-Encoding": "gzip, deflate"})
    seconds_between_requests = 60.0 / max(1, int(os.getenv("FEC_RPM", "15")))
    current_ids, filings_in_period = set(), None
    counts = {"new": 0, "skipped": 0, "no_sub_id": 0, "pages": 0}

    logger.info("[START] %s / %s -> %s", committee_id, period, RAW_CSV)
    progress = tqdm(desc=f"{committee_id}/{period}", unit="pg")
    with open(RAW_CSV, "a", newline="", encoding="utf-8") as handle, progress:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        if handle.tell() == 0:
            writer.writeheader()
        for page in iter_pages(session, params, seconds_between_requests):
            filings_in_period = (page.get("pagination") or {}).get("count") or filings_in_period
            if filings_in_period:
                progress.total = math.ceil(filings_in_period / PER_PAGE)
            progress.update(1)
            counts["pages"] += 1
            for result in page.get("results", []):
                sub_id = str(result.get("sub_id") or "").strip()
                current_ids.add(sub_id)
                if not sub_id:
                    counts["no_sub_id"] += 1
                elif sub_id in known:
                    counts["skipped"] += 1
                else:
                    known.add(sub_id)
                    writer.writerow(raw_row(sub_id, result))
                    counts["new"] += 1
            handle.flush()
    current_ids.discard("")

    # Only a complete scan may remove saved filings; a cut scan would look like missing filings.
    if filings_in_period and len(current_ids) == filings_in_period:
        drop_replaced(committee_id, period, current_ids)
    else:
        logger.warning("Scan saw %s of %s filings; no saved filing was removed", len(current_ids), filings_in_period)
    summary = f"new={counts['new']:,} skipped={counts['skipped']:,} no_sub_id={counts['no_sub_id']:,}"
    logger.info("[DONE] %s / %s: %s pages=%s file=%s", committee_id, period, summary, counts["pages"], RAW_CSV)


def main(argv: list[str] | None = None) -> int:
    """Check the committee and period, then pull new records."""
    parser = argparse.ArgumentParser(description="Check a committee's full FEC period and save new records.")
    parser.add_argument("committee_id", help="Committee ID from committees.csv.")
    period_help = "Two-year transaction period; an odd year means the period it ends in (default: the current one)."
    parser.add_argument("--period", type=int, default=date.today().year, help=period_help)
    args = parser.parse_args(argv)
    load_env()

    committee_id = args.committee_id.strip().upper()
    if committee_id not in committee_id_to_name():
        parser.error(f"{committee_id} is not configured in data/reference/committees.csv")
    period = args.period + args.period % 2

    logger.info("FEC pull - %s, period %s, full period, new records only", committee_id, period)
    try:
        pull_committee(committee_id, period)
    except PullError as error:
        logger.error("  %s", error)
        return 2
    except Exception as error:
        # An unexpected failure: the traceback says which line failed.
        logger.exception("  %s failed: %s: %s", committee_id, type(error).__name__, error)
        return 1
    logger.info("Done. Run clean.py next to process the new data.")
    return 0
