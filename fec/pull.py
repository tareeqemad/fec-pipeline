"""Pull one committee's contributions so the raw file matches FEC."""

import argparse
import csv
import logging
from collections.abc import Iterable, Iterator
from datetime import date
from decimal import Decimal, InvalidOperation
from time import monotonic, sleep

import requests
from tqdm import tqdm

from fec.shared import common, paths, receipts

logger = logging.getLogger(__name__)

API_URL = "https://api.open.fec.gov/v1/"
BASE_URL = f"{API_URL}schedules/schedule_a/"
PER_PAGE = 100
IDS_PER_LOOKUP = 50
PARTY_COMMITTEE_TYPES = {"X", "Y", "Z"}  # https://www.fec.gov/campaign-finance-data/committee-type-code-descriptions/
TEMPORARY_STATUSES = {429, 500, 502, 503, 504}
LONGEST_RETRY_DELAY = 120.0  # seconds, when the server gives no Retry-After
MAX_TOTAL_WAIT = 65 * 60
REQUEST_TIMEOUT = (10, 180)  # seconds to connect, seconds to read
USER_AGENT = "fec-pull/1.0"
REQUESTS_PER_MINUTE = "15"  # unless FEC_RPM says otherwise
_last_request = float("-inf")  # when the last request started

FILING_FIELDS = [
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
# What the donor filed, which an amendment may change.
DONOR_BOXES = [column for column in FILING_FIELDS if column.startswith("contributor_")]
SOURCE_FIELDS = {
    "fec_entity_type": "entity_type",
    "fec_contributor_id": "contributor_id",
    "fec_image_number": "image_number",
    "fec_line_number": "line_number",
    "fec_memo_code": "memo_code",
    "fec_receipt_text": "receipt_type_full",
    "fec_memo_text": "memo_text",
}
API_FIELDS = FILING_FIELDS + list(SOURCE_FIELDS.values())  # what the API is asked for
RAW_COLUMNS = FILING_FIELDS + list(SOURCE_FIELDS)  # the columns of contributions.csv
REPLACED_COLUMNS = ["old_sub_id", "new_sub_id", "committee_id", "period", "transaction_id", "replaced_on"]
EARMARKED_COLUMNS = ["committee_id", "committee_name", "candidate_name", "party", "office", "state", "district"]


# A pull cannot continue safely.
class PullError(RuntimeError):
    pass


# Check the committee and period, then pull new records.
def main() -> None:
    common.set_up_logging()
    parser = argparse.ArgumentParser(description="Save a committee's new FEC filings.")
    parser.add_argument("committee_id", help="Committee ID from committees.csv.")
    period_help = "Two-year transaction period; an odd year means the period it ends in (default: the current one)."
    parser.add_argument("--period", type=int, default=date.today().year, help=period_help)
    full_help = "Read the whole period, to find filings the FEC re-issued or added late (default: the newest only)."
    parser.add_argument("--full", action="store_true", help=full_help)
    args = parser.parse_args()
    common.read_env_file()

    committee_id = args.committee_id.strip().upper()
    if committee_id not in common.map_committee_names():
        logger.error("%s is not configured in data/reference/committees.csv", committee_id)
        raise SystemExit(1)
    period = args.period + args.period % 2

    try:
        scan = "full scan" if args.full else "newest filings only"
        logger.info("FEC pull - %s, period %s, %s", committee_id, period, scan)
        pull_committee(committee_id, period, args.full)
        add_earmarked_committees()
    except PullError as error:
        logger.error("  %s", error)
        raise SystemExit(1) from error
    logger.info("Done. Run clean.py next to process the new data.")


# Append new filings; a full scan drops replaced ones too.
def pull_committee(committee_id: str, period: int, full: bool) -> None:
    query = _build_query(committee_id, period)
    paths.RAW_FILINGS.parent.mkdir(parents=True, exist_ok=True)
    saved_dates = read_saved_dates(committee_id, period)
    known = set(saved_dates)
    logger.info("[SCAN] period %s; skipping %s saved sub_id values", period, f"{len(known):,}")
    logger.info("[START] %s / %s -> %s", committee_id, period, paths.RAW_FILINGS)
    pages = iter_pages(query)
    if not full:
        last_saved = max(saved_dates.values(), default="")
        logger.info("[QUICK] reading only the filings since %s", last_saved or "the start of the period")
        pages = _stop_before(pages, last_saved)
    counts, current_ids, filings_in_period = _append_new_filings(pages, known, full, f"{committee_id}/{period}")
    if not full:
        _compare_counts(len(known), filings_in_period or 0)
    elif filings_in_period and len(current_ids) == filings_in_period:
        drop_replaced(committee_id, period, current_ids)
    else:
        logger.warning("Scan saw %s of %s filings; no saved filing was removed", len(current_ids), filings_in_period)
    summary = (
        f"{counts['new']:,} new filings added, {counts['skipped']:,} read again, {counts['no_sub_id']:,} without an ID"
    )
    logger.info(
        "[DONE] %s / %s: %s, %s pages, in %s", committee_id, period, summary, counts["pages"], paths.RAW_FILINGS
    )


# Yield pages until one ends before the last saved date.
def _stop_before(pages: Iterator[dict], last_saved: str) -> Iterator[dict]:
    for page in pages:
        yield page
        results = page.get("results") or [{}]
        oldest = str(results[-1].get("contribution_receipt_date") or "")[:10]
        if oldest < last_saved:
            return


# Warn when the FEC lists another number than is saved.
def _compare_counts(saved: int, filings_in_period: int) -> None:
    if saved == filings_in_period:
        logger.info("[COUNT] the FEC lists %s filings and all are saved", f"{saved:,}")
        return
    logger.warning(
        "The FEC lists %s filings and %s are saved: run the same command with --full", filings_in_period, saved
    )


# Return the query of one committee's period, newest first.
def _build_query(committee_id: str, period: int) -> dict:
    api_key = common.get_env("FEC_API_KEY")
    if not api_key:
        raise PullError("missing env FEC_API_KEY - check .env file")
    return {
        "api_key": api_key,
        "committee_id": committee_id,
        "two_year_transaction_period": period,
        "sort": "-contribution_receipt_date",
        "per_page": PER_PAGE,
        "fields": ",".join(API_FIELDS),
    }


# Return the saved filings of this committee and period, dated.
def read_saved_dates(committee_id: str, period: int) -> dict[str, str]:
    if not paths.RAW_FILINGS.exists() or paths.RAW_FILINGS.stat().st_size == 0:
        return {}
    with open(paths.RAW_FILINGS, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != RAW_COLUMNS:
            raise PullError(f"{paths.RAW_FILINGS} has other columns than a pulled row: {reader.fieldnames}")
        rows = list(reader)
    _check_rows_are_whole(rows)
    return {row["sub_id"]: row["contribution_receipt_date"] for row in _select_period_rows(rows, committee_id, period)}


# Stop on a row an interrupted pull left unfinished.
def _check_rows_are_whole(rows: list[dict]) -> None:
    with open(paths.RAW_FILINGS, "rb") as handle:
        handle.seek(-1, 2)
        ends_whole = handle.read() == b"\n"
    broken = [row["sub_id"] for row in rows if None in row or None in row.values()]
    if broken or not ends_whole:
        where = f"the row of sub_id {broken[0]}" if broken else "the last row"
        raise PullError(f"{paths.RAW_FILINGS} was cut by an interrupted run: delete {where} and pull again")


# Yield the saved rows of one committee and period.
def _select_period_rows(rows: Iterable[dict], committee_id: str, period: int) -> Iterator[dict]:
    period_text = str(period)
    for row in rows:
        if row["committee_id"] == committee_id and row["two_year_transaction_period"] == period_text:
            yield row


# Yield every page of one query, following the cursor.
def iter_pages(params: dict) -> Iterator[dict]:
    params = dict(params)
    session, pause = _open_session()
    while True:
        page = fetch_page(session, BASE_URL, params, pause)
        yield page
        cursor = (page.get("pagination") or {}).get("last_indexes")
        if not page.get("results") or not cursor:
            return
        params["last_contribution_receipt_date"] = cursor.get("last_contribution_receipt_date")
        params["last_index"] = cursor.get("last_index")


# Return a session, and the seconds between two requests.
def _open_session() -> tuple[requests.Session, float]:
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Accept-Encoding": "gzip, deflate"})
    return session, 60.0 / max(1, int(common.get_env("FEC_RPM", REQUESTS_PER_MINUTE)))


# Fetch one page, waiting and asking again on failure.
def fetch_page(session: requests.Session, url: str, params: dict, pause: float) -> dict:
    global _last_request
    attempt, waited = 0, 0.0
    while True:
        wait = _last_request + pause - monotonic()
        if wait > 0:
            sleep(wait)
        _last_request = monotonic()
        response = None
        try:
            response = session.get(url, params=params, timeout=REQUEST_TIMEOUT)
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


# Return the JSON of an answer; stop on a refusal.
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
        raise PullError(str(error).replace(api_key, "***")) from error


# Return how long to wait before asking again.
def _get_retry_delay(attempt: int, response: requests.Response | None) -> float:
    backoff = min(LONGEST_RETRY_DELAY, 2 ** (attempt - 1))
    if response is None:
        return backoff
    try:
        return max(1.0, float(response.headers.get("Retry-After")))
    except (TypeError, ValueError):
        return backoff


# Append new filings; return counts, listed IDs, the FEC's count.
def _append_new_filings(
    pages: Iterator[dict], known: set[str], full: bool, label: str
) -> tuple[dict, set[str], int | None]:
    counts = {"new": 0, "skipped": 0, "no_sub_id": 0, "pages": 0}
    current_ids, filings_in_period = set(), None
    shown_ids = current_ids if full else known
    with (
        open(paths.RAW_FILINGS, "a", newline="", encoding="utf-8") as handle,
        tqdm(desc=label, unit=" filings", initial=len(shown_ids)) as progress,
    ):
        writer = csv.DictWriter(handle, fieldnames=RAW_COLUMNS, lineterminator="\n")
        if handle.tell() == 0:
            writer.writeheader()
        for page in pages:
            filings_in_period = (page.get("pagination") or {}).get("count") or filings_in_period
            counts["pages"] += 1
            _write_page(page.get("results", []), writer, known, counts, current_ids)
            handle.flush()
            progress.total = filings_in_period
            progress.update(len(shown_ids) - progress.n)
    return counts, current_ids, filings_in_period


# Write one page's new filings; count the others.
def _write_page(
    results: list[dict], writer: csv.DictWriter, known: set[str], counts: dict, current_ids: set[str]
) -> None:
    for result in results:
        sub_id = str(result.get("sub_id") or "").strip()
        if not sub_id:
            counts["no_sub_id"] += 1
            continue
        current_ids.add(sub_id)
        if sub_id in known:
            counts["skipped"] += 1
        else:
            known.add(sub_id)
            writer.writerow(build_raw_row(sub_id, result))
            counts["new"] += 1


# Build the raw row of one filing.
def build_raw_row(sub_id: str, result: dict) -> dict:
    filed_date = str(result.get("contribution_receipt_date") or "")
    return (
        {field: result.get(field) for field in FILING_FIELDS}
        | {
            "sub_id": sub_id,
            "contribution_receipt_date": filed_date[:10] if filed_date.strip() else None,
            "contribution_receipt_amount": read_amount(sub_id, result.get("contribution_receipt_amount")),
        }
        | {column: str(result.get(field) or "").strip().upper() for column, field in SOURCE_FIELDS.items()}
    )


# Return a filed amount; stop on a non-number.
def read_amount(sub_id: str, amount: object) -> Decimal:
    try:
        value = Decimal(str(amount).strip())
    except InvalidOperation as error:
        raise PullError(f"sub_id {sub_id} has the amount {amount!r}, not a number") from error
    if not value.is_finite():
        raise PullError(f"sub_id {sub_id} has the amount {amount!r}, not a number")
    return value


# Drop saved filings the FEC no longer lists.
def drop_replaced(committee_id: str, period: int, current_ids: set[str]) -> None:
    saved = common.read_rows(paths.RAW_FILINGS)
    in_period = list(_select_period_rows(saved, committee_id, period))
    successor = {row["transaction_id"]: row["sub_id"] for row in in_period if row["sub_id"] in current_ids}
    successor.pop("", None)
    gone = [row for row in in_period if row["sub_id"] not in current_ids]
    if not gone:
        return
    new_id_of = {row["sub_id"]: successor.get(row["transaction_id"], "") for row in gone}

    filed = {row["sub_id"]: [row[column] for column in DONOR_BOXES] for row in in_period}
    amended = {old for old, new in new_id_of.items() if new and filed[old] != filed[new]}
    _move_anchors({old: new for old, new in new_id_of.items() if new}, amended)
    _record_replaced(gone, new_id_of)
    common.write_rows_atomic(paths.RAW_FILINGS, RAW_COLUMNS, [row for row in saved if row["sub_id"] not in new_id_of])
    withdrawn = sum(1 for new in new_id_of.values() if not new)
    logger.info("[REPLACED] %s filings the FEC re-issued, %s it no longer lists", len(gone) - withdrawn, withdrawn)


# Point rule rows and key cache at replacing filings.
def _move_anchors(new_id_of: dict[str, str], amended: set[str]) -> None:
    for path in [*paths.RULE_FILE_PATHS, paths.DONOR_KEYS_CACHE]:
        if not path.exists():
            continue
        rows = common.read_rows(path)
        moved = [
            (row, column) for row in rows for column in common.RULE_SUB_ID_COLUMNS if row.get(column, "") in new_id_of
        ]
        for row, column in moved:
            old = row[column]
            row[column] = new_id_of[old]
            if old in amended and path != paths.DONOR_KEYS_CACHE:
                logger.warning("%s: the FEC changed the text of filing %s; read its row again", path.name, row[column])
        if moved:
            common.write_rows_atomic(path, list(rows[0]), rows)


# Add the dropped filings to replaced_filings.csv.
def _record_replaced(gone: list[dict], new_id_of: dict[str, str]) -> None:
    today = date.today().isoformat()
    recorded = set()
    if paths.REPLACED_FILINGS.exists():
        recorded = {row["old_sub_id"] for row in common.read_rows(paths.REPLACED_FILINGS)}
    with open(paths.REPLACED_FILINGS, "a", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        if handle.tell() == 0:
            writer.writerow(REPLACED_COLUMNS)
        for row in (row for row in gone if row["sub_id"] not in recorded):
            writer.writerow(
                [
                    row["sub_id"],
                    new_id_of[row["sub_id"]],
                    row["committee_id"],
                    row["two_year_transaction_period"],
                    row["transaction_id"],
                    today,
                ]
            )


# Look up the campaigns of earmarked gifts not yet listed.
def add_earmarked_committees() -> None:
    path = paths.EARMARKED_COMMITTEES
    listed = common.read_rows(path) if path.exists() else []
    dated = {(row["contribution_receipt_date"], row["fec_receipt_text"]) for row in common.read_rows(paths.RAW_FILINGS)}
    earmarks = [receipts.read_earmark(text) for _, text in sorted(dated)]
    filed_names = {committee_id: name for committee_id, name in earmarks if name}
    known = {committee_id for committee_id, _ in earmarks} - {""}
    missing = sorted(known - {row["committee_id"] for row in listed})
    if not missing:
        return
    committees = _look_up("committees", "committee_id", missing)
    candidate_of = {key: _choose_candidate_id(committee) for key, committee in committees.items()}
    candidates = _look_up("candidates", "candidate_id", sorted(set(candidate_of.values()) - {""}))
    added = [
        _build_earmarked_row(
            key, filed_names.get(key, ""), committees.get(key, {}), candidates.get(candidate_of.get(key), {})
        )
        for key in missing
    ]
    rows = sorted([*listed, *added], key=lambda row: row["committee_id"])
    common.write_rows_atomic(path, EARMARKED_COLUMNS, rows)
    logger.info("[EARMARKS] %s campaigns added to %s", len(added), path.name)


# Return the FEC's records of these IDs, by ID.
def _look_up(kind: str, id_field: str, ids: list[str]) -> dict[str, dict]:
    session, pause = _open_session()
    found = {}
    for start in range(0, len(ids), IDS_PER_LOOKUP):
        params = {
            "api_key": common.get_env("FEC_API_KEY"),
            id_field: ids[start : start + IDS_PER_LOOKUP],
            "per_page": PER_PAGE,
        }
        page = fetch_page(session, f"{API_URL}{kind}/", params, pause)
        found |= {record[id_field]: record for record in page.get("results", [])}
    return found


# Return a campaign's candidate ID; '' for a party.
def _choose_candidate_id(committee: dict) -> str:
    ids = [] if committee.get("committee_type") in PARTY_COMMITTEE_TYPES else committee.get("candidate_ids") or []
    of_office = [each for each in ids if each[0] == committee.get("committee_type")]
    return (of_office or ids or [""])[-1]


# Build the row of one earmarked committee.
def _build_earmarked_row(committee_id: str, filed_name: str, committee: dict, candidate: dict) -> dict:
    return {
        "committee_id": committee_id,
        "committee_name": filed_name or common.uppercase_text(committee.get("name")),
        "candidate_name": common.uppercase_text(candidate.get("name")),
        "party": candidate.get("party") or committee.get("party") or "",
        "office": candidate.get("office") or "",
        "state": candidate.get("state") or "",
        "district": candidate.get("district") or "",
    }
