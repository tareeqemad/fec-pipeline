"""Pull one committee's contributions so the raw file matches FEC."""

import argparse
import csv
import math
from collections.abc import Iterator
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from time import monotonic, sleep

import requests
from tqdm import tqdm

from fec import common, paths, rules

logger = common.get_logger(__name__)

BASE_URL = "https://api.open.fec.gov/v1/schedules/schedule_a/"
PER_PAGE = 100
TEMPORARY_STATUSES = {429, 500, 502, 503, 504}
LONGEST_RETRY_DELAY = 120.0  # seconds, when the server gives no Retry-After
MAX_TOTAL_WAIT = 65 * 60
REQUEST_TIMEOUT = (10, 180)  # seconds to connect, seconds to read
USER_AGENT = "fec-pull/1.0"
REQUESTS_PER_MINUTE = "15"  # unless FEC_RPM says otherwise
SAVE_EVERY_PAGES = 50  # the source-field fill saves its work this often
_last_request = float("-inf")  # when the last request started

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
SOURCE_FIELDS = {
    "fec_entity_type": "entity_type",
    "fec_contributor_id": "contributor_id",
    "fec_image_number": "image_number",
}
FIELDS = RAW_FIELDS + list(SOURCE_FIELDS.values())  # what the API is asked for
COLUMNS = RAW_FIELDS + list(SOURCE_FIELDS)  # the columns of contributions.csv
REPLACED_COLUMNS = ["old_sub_id", "new_sub_id", "committee_id", "period", "transaction_id", "replaced_on"]


class PullError(RuntimeError):
    """A pull cannot continue safely."""


def main(argv: list[str] | None = None) -> None:
    """Check the committee and period, then pull new records."""
    parser = argparse.ArgumentParser(description="Check a committee's full FEC period and save new records.")
    parser.add_argument("committee_id", help="Committee ID from committees.csv.")
    period_help = "Two-year transaction period; an odd year means the period it ends in (default: the current one)."
    parser.add_argument("--period", type=int, default=date.today().year, help=period_help)
    fill_help = "Only fill the FEC's entity type, contributor ID and image number of saved filings that lack them."
    parser.add_argument("--fill-source-fields", action="store_true", help=fill_help)
    args = parser.parse_args(argv)
    common.load_env()

    committee_id = args.committee_id.strip().upper()
    if committee_id not in common.map_committee_names():
        parser.error(f"{committee_id} is not configured in data/reference/committees.csv")
    period = args.period + args.period % 2

    try:
        if args.fill_source_fields:
            logger.info("FEC source fields - %s, period %s, saved filings that lack them", committee_id, period)
            fill_source_fields(committee_id, period)
            return
        logger.info("FEC pull - %s, period %s, full period, new records only", committee_id, period)
        pull_committee(committee_id, period)
    except PullError as error:
        logger.error("  %s", error)
        raise SystemExit(1) from error
    logger.info("Done. Run clean.py next to process the new data.")


def pull_committee(committee_id: str, period: int) -> None:
    """Append new filings, then drop those the FEC dropped."""
    query = _build_query(committee_id, period)
    paths.RAW_FILINGS.parent.mkdir(parents=True, exist_ok=True)
    known = read_saved_ids(paths.RAW_FILINGS, committee_id, period)
    logger.info("[SCAN] period %s; skipping %s saved sub_id values", period, f"{len(known):,}")
    logger.info("[START] %s / %s -> %s", committee_id, period, paths.RAW_FILINGS)
    pages = iter_pages(query)
    counts = _append_new_filings(pages, known, f"{committee_id}/{period}")
    current_ids, filings_in_period = counts.pop("current_ids"), counts.pop("filings_in_period")
    current_ids.discard("")

    if filings_in_period and len(current_ids) == filings_in_period:
        drop_replaced(committee_id, period, current_ids)
    else:
        logger.warning("Scan saw %s of %s filings; no saved filing was removed", len(current_ids), filings_in_period)
    summary = f"new={counts['new']:,} skipped={counts['skipped']:,} no_sub_id={counts['no_sub_id']:,}"
    logger.info(
        "[DONE] %s / %s: %s pages=%s file=%s", committee_id, period, summary, counts["pages"], paths.RAW_FILINGS
    )


def fill_source_fields(committee_id: str, period: int) -> None:
    """Fill saved filings' missing FEC source columns."""
    rows = common.read_rows(paths.RAW_FILINGS)
    lacking = {
        row["sub_id"]: row
        for row in rows
        if (row["committee_id"], row["two_year_transaction_period"]) == (committee_id, str(period))
        and not row["fec_entity_type"]
    }
    if not lacking:
        logger.info("[DONE] %s / %s: every saved filing has its source fields", committee_id, period)
        return
    query = _build_query(committee_id, period)
    query["max_date"] = max(row["contribution_receipt_date"] for row in lacking.values())
    logger.info("[START] %s / %s: %s filings to fill, up to %s", committee_id, period, len(lacking), query["max_date"])
    filled = 0
    try:
        for page_number, page in enumerate(iter_pages(query), start=1):
            for result in page.get("results", []):
                row = lacking.pop(str(result.get("sub_id") or "").strip(), None)
                if row is not None:
                    row.update(read_source_fields(result))
                    filled += 1
            if page_number % SAVE_EVERY_PAGES == 0:
                _write_rows(paths.RAW_FILINGS, COLUMNS, rows)
            if not lacking:
                break
    finally:
        _write_rows(paths.RAW_FILINGS, COLUMNS, rows)
    logger.info("[DONE] %s / %s: %s filled, %s the FEC did not list", committee_id, period, filled, len(lacking))


def _build_query(committee_id: str, period: int) -> dict:
    """Return the query of one committee's period, newest first."""
    api_key = common.get_env("FEC_API_KEY")
    if not api_key:
        raise PullError("missing env FEC_API_KEY - check .env file")
    return {
        "api_key": api_key,
        "committee_id": committee_id,
        "two_year_transaction_period": period,
        "sort": "-contribution_receipt_date",
        "per_page": PER_PAGE,
        "fields": ",".join(FIELDS),
    }


def read_saved_ids(csv_path: Path, committee_id: str, period: int) -> set[str]:
    """Return the filing IDs saved for this committee and period."""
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


def iter_pages(params: dict) -> Iterator[dict]:
    """Yield every page of one query, following the cursor."""
    params = dict(params)
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Accept-Encoding": "gzip, deflate"})
    seconds_between_requests = 60.0 / max(1, int(common.get_env("FEC_RPM", REQUESTS_PER_MINUTE)))
    while True:
        page = fetch_page(session, params, seconds_between_requests)
        yield page
        cursor = (page.get("pagination") or {}).get("last_indexes")
        if not page.get("results") or not cursor:
            return
        params["last_contribution_receipt_date"] = cursor.get("last_contribution_receipt_date")
        params["last_index"] = cursor.get("last_index")


def fetch_page(session: requests.Session, params: dict, seconds_between_requests: float) -> dict:
    """Fetch one page, waiting and asking again on failure."""
    global _last_request
    attempt, waited = 0, 0.0
    while True:
        wait = _last_request + seconds_between_requests - monotonic()
        if wait > 0:
            sleep(wait)
        _last_request = monotonic()
        response = None
        try:
            response = session.get(BASE_URL, params=params, timeout=REQUEST_TIMEOUT)
            failure = f"HTTP {response.status_code}"
            if "OVER_RATE_LIMIT" in response.text:
                failure = "FEC rate limit"
            elif response.status_code not in TEMPORARY_STATUSES:
                return _read_answer(response, params["api_key"])
        except requests.exceptions.RequestException as error:
            failure = type(error).__name__
        attempt += 1
        delay = _get_retry_delay(attempt, response)
        if waited + delay > MAX_TOTAL_WAIT:
            raise PullError(f"{failure}: the FEC did not answer after {waited / 60:.0f} minutes of waiting")
        waited += delay
        logger.warning("%s; retrying in %.1fs (waited %.1f min)", failure, delay, waited / 60)
        sleep(delay)


def _read_answer(response: requests.Response, api_key: str) -> dict:
    """Return the JSON of an answer; stop on a refusal."""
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
        raise PullError(str(error).replace(api_key, "***")) from error


def _get_retry_delay(attempt: int, response: requests.Response | None) -> float:
    """Return how long to wait before asking again."""
    try:
        return max(1.0, float(response.headers.get("Retry-After")))
    except (AttributeError, TypeError, ValueError):
        return min(LONGEST_RETRY_DELAY, 2 ** (attempt - 1))


def _append_new_filings(pages: Iterator[dict], known: set[str], label: str) -> dict:
    """Append each new filing to the raw file; count them."""
    counts = {"new": 0, "skipped": 0, "no_sub_id": 0, "pages": 0, "current_ids": set(), "filings_in_period": None}
    with open(paths.RAW_FILINGS, "a", newline="", encoding="utf-8") as handle, tqdm(desc=label, unit="pg") as progress:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        if handle.tell() == 0:
            writer.writeheader()
        for page in pages:
            counts["filings_in_period"] = (page.get("pagination") or {}).get("count") or counts["filings_in_period"]
            if counts["filings_in_period"]:
                progress.total = math.ceil(counts["filings_in_period"] / PER_PAGE)
            progress.update(1)
            counts["pages"] += 1
            _write_page(page.get("results", []), writer, known, counts)
            handle.flush()
    return counts


def _write_page(results: list[dict], writer: csv.DictWriter, known: set[str], counts: dict) -> None:
    """Write one page's new filings; count the others."""
    for result in results:
        sub_id = str(result.get("sub_id") or "").strip()
        counts["current_ids"].add(sub_id)
        if not sub_id:
            counts["no_sub_id"] += 1
        elif sub_id in known:
            counts["skipped"] += 1
        else:
            known.add(sub_id)
            writer.writerow(build_raw_row(sub_id, result))
            counts["new"] += 1


def build_raw_row(sub_id: str, result: dict) -> dict:
    """Build the raw row of one filing."""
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
    row.update(read_source_fields(result))
    return row


def read_source_fields(result: dict) -> dict:
    """Return the FEC's entity type, contributor ID and image number."""
    return {column: str(result.get(field) or "").strip().upper() for column, field in SOURCE_FIELDS.items()}


def drop_replaced(committee_id: str, period: int, current_ids: set[str]) -> None:
    """Drop saved filings the FEC no longer lists."""
    saved = common.read_rows(paths.RAW_FILINGS)
    in_period = [
        row for row in saved if (row["committee_id"], row["two_year_transaction_period"]) == (committee_id, str(period))
    ]
    successor = {row["transaction_id"]: row["sub_id"] for row in in_period if row["sub_id"] in current_ids}
    gone = [row for row in in_period if row["sub_id"] not in current_ids]
    if not gone:
        return
    new_id_of = {row["sub_id"]: successor.get(row["transaction_id"], "") for row in gone}

    is_new = not paths.REPLACED_FILINGS.exists() or paths.REPLACED_FILINGS.stat().st_size == 0
    with open(paths.REPLACED_FILINGS, "a", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        if is_new:
            writer.writerow(REPLACED_COLUMNS)
        for row in gone:
            old = row["sub_id"]
            writer.writerow(
                [old, new_id_of[old], committee_id, period, row["transaction_id"], date.today().isoformat()]
            )
    _move_anchors({old: new for old, new in new_id_of.items() if new})
    _write_rows(paths.RAW_FILINGS, COLUMNS, [row for row in saved if row["sub_id"] not in new_id_of])
    withdrawn = sum(1 for new in new_id_of.values() if not new)
    logger.info("[REPLACED] %s filings the FEC re-issued, %s it no longer lists", len(gone) - withdrawn, withdrawn)


def _move_anchors(new_id_of: dict[str, str]) -> None:
    """Point rule rows and key cache at replacing filings."""
    for path in [*rules.find_rule_paths(), paths.DONOR_KEYS_CACHE]:
        if not path.exists():
            continue
        rows = common.read_rows(path)
        moved = [
            (row, column) for row in rows for column in common.RULE_SUB_ID_COLUMNS if row.get(column, "") in new_id_of
        ]
        for row, column in moved:
            row[column] = new_id_of[row[column]]
        if moved:
            _write_rows(path, list(rows[0]), rows)


def _write_rows(path: Path, columns: list[str], rows: list[dict]) -> None:
    """Write a file beside the old one, then replace it."""
    temporary = path.with_name(path.name + ".tmp")
    with open(temporary, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    common.replace_file(temporary, path)
