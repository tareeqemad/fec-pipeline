"""Pull one committee's contributions so the raw file matches FEC."""

import argparse
import csv
import math
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from time import monotonic, sleep

import requests
from tqdm import tqdm

from fec import common, paths, publication, receipts, rules

logger = common.get_logger(__name__)

BASE_URL = "https://api.open.fec.gov/v1/schedules/schedule_a/"
PER_PAGE = 100
TEMPORARY_STATUSES = {429, 500, 502, 503, 504}
LONGEST_RETRY_DELAY = 120.0  # seconds, when the server gives no Retry-After
MAX_TOTAL_WAIT = 65 * 60
REQUEST_TIMEOUT = (10, 180)  # seconds to connect, seconds to read
USER_AGENT = "fec-pull/1.0"
REQUESTS_PER_MINUTE = "15"  # unless FEC_RPM says otherwise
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
    "contribution_receipt_date",
    "contribution_receipt_amount",
]
SOURCE_FIELDS = {
    "fec_entity_type": "entity_type",
    "fec_contributor_id": "contributor_id",
    "fec_image_number": "image_number",
}
FIELDS = RAW_FIELDS + list(SOURCE_FIELDS.values()) + list(receipts.FIELDS)  # what the API is asked for
COLUMNS = RAW_FIELDS + list(SOURCE_FIELDS)  # the columns of contributions.csv
REPLACED_COLUMNS = ["old_sub_id", "new_sub_id", "committee_id", "period", "transaction_id", "replaced_on"]


class PullError(RuntimeError):
    """A pull cannot continue safely."""


def main() -> None:
    """Check the committee and period, then pull new records."""
    parser = argparse.ArgumentParser(description="Check a committee's full FEC period and save new records.")
    parser.add_argument("committee_id", help="Committee ID from committees.csv.")
    period_help = "Two-year transaction period; an odd year means the period it ends in (default: the current one)."
    parser.add_argument("--period", type=int, default=date.today().year, help=period_help)
    args = parser.parse_args()
    common.load_env()

    committee_id = args.committee_id.strip().upper()
    if committee_id not in common.map_committee_names():
        logger.error("%s is not configured in data/reference/committees.csv", committee_id)
        raise SystemExit(1)
    period = args.period + args.period % 2

    try:
        logger.info("FEC pull - %s, period %s, full period, new records only", committee_id, period)
        pull_committee(committee_id, period)
    except (OSError, ValueError, PullError) as error:
        logger.error("  %s", error)
        raise SystemExit(1) from error
    logger.info("Done. Run clean.py next to process the new data.")


def pull_committee(committee_id: str, period: int) -> None:
    """Publish one complete period without exposing partial pages."""
    query = _build_query(committee_id, period)
    paths.RAW_FILINGS.parent.mkdir(parents=True, exist_ok=True)
    publication.recover(
        [
            paths.RECEIPT_TYPES,
            paths.REPLACED_FILINGS,
            *rules.find_rule_paths(),
            paths.DONOR_KEYS_CACHE,
            paths.RAW_FILINGS,
        ]
    )
    saved = read_saved_rows()
    types = {}
    current = scan_period(iter_pages(query), committee_id, period, types)
    known = {row["sub_id"] for row in _select_period_rows(saved, committee_id, period)}
    if not current and known:
        raise PullError("Empty response for a saved period; verify withdrawals before replacing it")
    additions = {sid: row for sid, row in current.items() if sid not in known}
    for row in saved:
        sid = row["sub_id"]
        if sid in additions:
            raise PullError(f"sub_id {sid} already belongs to another committee or period")
        if sid in current:
            check_existing(row, current[sid])
    gone = known - current.keys()
    files = record_replacements(saved, committee_id, period, current) if gone else {}
    cached = read_receipt_types()
    if gone or any(cached.get(sid) != row for sid, row in types.items()):
        for sid in gone:
            cached.pop(sid, None)
        cached.update(types)
        paths.RECEIPT_TYPES.parent.mkdir(parents=True, exist_ok=True)
        files[paths.RECEIPT_TYPES] = (receipts.COLUMNS, list(cached.values()))
    if gone or additions:
        kept = [row for row in saved if row["sub_id"] not in gone]
        files[paths.RAW_FILINGS] = (COLUMNS, kept + list(additions.values()))
    if files:
        publication.publish(files)
    logger.info("[DONE] %s / %s: new=%s removed=%s", committee_id, period, len(additions), len(gone))


def read_receipt_types() -> dict[str, dict]:
    """Read existing transaction metadata without changing raw filings."""
    if not paths.RECEIPT_TYPES.exists():
        return {}
    rows = common.read_rows(paths.RECEIPT_TYPES)
    indexed = {row["sub_id"]: row for row in rows}
    if len(indexed) != len(rows) or (rows and list(rows[0]) != receipts.COLUMNS):
        raise PullError("Invalid receipt metadata cache")
    return indexed


def _source_text(field: str, value: object) -> str:
    """Compare API text despite escaped apostrophes in older exports."""
    text = "" if value is None else str(value)
    if field in {"contributor_name", "contributor_employer", "contributor_occupation"}:
        return text.replace("''", "'")
    return text


def check_existing(saved: dict, reported: dict) -> None:
    """Reject conflicting transactions before publishing any changes."""
    sid = saved["sub_id"]
    amount = "contribution_receipt_amount"
    if read_amount(sid, saved[amount]) != reported[amount] or saved["transaction_id"] != reported["transaction_id"]:
        raise PullError(f"sub_id {sid} changed transaction or amount; review before updating")

    changed = [
        field
        for field in COLUMNS
        if field != amount and _source_text(field, saved[field]) != _source_text(field, reported[field])
    ]
    if changed:
        raise PullError(f"sub_id {sid} changed {', '.join(changed)}; review before updating")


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


def read_saved_rows() -> list[dict]:
    """Read saved filings after checking the header."""
    if not paths.RAW_FILINGS.exists() or not paths.RAW_FILINGS.stat().st_size:
        return []
    with open(paths.RAW_FILINGS, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != COLUMNS:
            raise PullError(f"Unexpected columns in {paths.RAW_FILINGS}: {reader.fieldnames}")
        return list(reader)


def _select_period_rows(rows: list[dict], committee_id: str, period: int) -> list[dict]:
    """Return the saved rows of one committee and period."""
    return [
        row for row in rows if row["committee_id"] == committee_id and row["two_year_transaction_period"] == str(period)
    ]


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
    backoff = min(LONGEST_RETRY_DELAY, 2 ** (attempt - 1))
    if response is None:
        return backoff
    try:
        return max(1.0, float(response.headers.get("Retry-After")))
    except (TypeError, ValueError):
        return backoff


def scan_period(pages: Iterator[dict], committee: str, period: int, types: dict | None = None) -> dict[str, dict]:
    """Check the complete scan before writing any filings."""
    current = {}
    expected = None
    transactions = set()
    with tqdm(desc=f"{committee}/{period}", unit="pg") as progress:
        for page in pages:
            pagination = page.get("pagination") or {}
            if pagination.get("is_count_exact") is False:
                raise PullError("FEC returned an approximate count")
            count = pagination.get("count")
            if not isinstance(count, int) or (expected is not None and count != expected):
                raise PullError("Missing or changing FEC count")
            expected = count
            progress.total = math.ceil(count / PER_PAGE)
            progress.update(1)
            for result in page.get("results", []):
                sid = str(result.get("sub_id") or "").strip()
                if not sid or sid in current:
                    raise PullError(f"Missing or duplicate sub_id {sid}")
                if result.get("committee_id") != committee or str(result.get("two_year_transaction_period")) != str(
                    period
                ):
                    raise PullError(f"Unexpected committee or period for sub_id {sid}")
                transaction = result.get("transaction_id")
                if not transaction or transaction in transactions:
                    raise PullError(f"Missing or duplicate transaction for sub_id {sid}")
                transactions.add(transaction)
                current[sid] = build_raw_row(sid, result)
                if types is not None:
                    types[sid] = receipt_metadata(sid, result)
    if len(current) != expected:
        raise PullError(f"Incomplete scan: saw {len(current)} of {expected} filings")
    return current


def receipt_metadata(sid: str, result: dict) -> dict:
    """Preserve classification fields exactly, including false and zero."""
    return {"sub_id": sid} | {
        field: "" if result.get(field) is None else str(result[field]) for field in receipts.FIELDS
    }


def build_raw_row(sub_id: str, result: dict) -> dict:
    """Build the raw row of one filing."""
    filed_date = str(result.get("contribution_receipt_date") or "")
    return (
        {field: result.get(field) for field in RAW_FIELDS}
        | {
            "sub_id": sub_id,
            "contribution_receipt_date": filed_date[:10] if filed_date.strip() else None,
            "contribution_receipt_amount": read_amount(sub_id, result.get("contribution_receipt_amount")),
        }
        | {column: str(result.get(field) or "").strip().upper() for column, field in SOURCE_FIELDS.items()}
    )


def read_amount(sub_id: str, amount: object) -> Decimal:
    """Require a database-safe amount and identify the offending filing."""
    try:
        return common.exact_amount(amount)
    except ValueError as error:
        raise PullError(f"sub_id {sub_id}: {error}") from error


def record_replacements(saved: list[dict], committee_id: str, period: int, current_ids: dict[str, dict]) -> dict:
    """Record withdrawals and move anchors to replacement transactions."""
    in_period = _select_period_rows(saved, committee_id, period)
    successor = {row["transaction_id"]: sid for sid, row in current_ids.items()}
    gone = [row for row in in_period if row["sub_id"] not in current_ids]
    new_id_of = {row["sub_id"]: successor.get(row["transaction_id"], "") for row in gone}

    history = []
    if paths.REPLACED_FILINGS.exists() and paths.REPLACED_FILINGS.stat().st_size:
        history = common.read_rows(paths.REPLACED_FILINGS)
    for row in gone:
        old = row["sub_id"]
        values = [old, new_id_of[old], committee_id, period, row["transaction_id"], date.today().isoformat()]
        history.append(dict(zip(REPLACED_COLUMNS, values, strict=True)))
    files = {paths.REPLACED_FILINGS: (REPLACED_COLUMNS, history)}
    files.update(_move_anchors({old: new for old, new in new_id_of.items() if new}))
    return files


def _move_anchors(new_id_of: dict[str, str]) -> dict:
    """Point rule rows and key cache at replacing filings."""
    files = {}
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
            files[path] = (list(rows[0]), rows)
    return files
