"""Pull one committee's contributions so the raw file matches FEC."""

import argparse
import csv
import logging
import re
import time
from collections.abc import Iterable, Iterator
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import cache
from itertools import chain

import requests
from tqdm import tqdm
from tqdm.contrib.logging import logging_redirect_tqdm

from fec.shared import committee_list, files, paths, receipts, rules, runs, text_tools

logger = logging.getLogger(__name__)

_API_URL = "https://api.open.fec.gov/v1/"
BASE_URL = f"{_API_URL}schedules/schedule_a/"
PER_PAGE = 100
_IDS_PER_LOOKUP = 50
# https://www.fec.gov/campaign-finance-data/committee-type-code-descriptions/
_PARTY_COMMITTEE_TYPES = {"X", "Y", "Z"}
_TEMPORARY_STATUSES = {429, 500, 502, 503, 504}
# Seconds, when the server gives no Retry-After.
_LONGEST_RETRY_DELAY = 120.0
_MAX_TOTAL_WAIT = 65 * 60
# Seconds to connect, seconds to read.
REQUEST_TIMEOUT = (10, 180)
_USER_AGENT = "fec-pull/1.0"
# Unless FEC_RPM says otherwise.
_REQUESTS_PER_MINUTE = "15"
_PROGRESS_LINE = (
    "{desc}: {percentage:3.0f}%|{bar}| {n_fmt} of {total_fmt} read{postfix} [{elapsed}, about {remaining} left]"
)
# When the last request started.
_last_request = float("-inf")

_FILING_FIELDS = [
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
_DONOR_BOXES = [column for column in _FILING_FIELDS if column.startswith("contributor_")]
_SOURCE_FIELDS = {
    "fec_entity_type": "entity_type",
    "fec_contributor_id": "contributor_id",
    "fec_image_number": "image_number",
    "fec_line_number": "line_number",
    "fec_memo_code": "memo_code",
    "fec_receipt_text": "receipt_type_full",
    "fec_memo_text": "memo_text",
}
# What the API is asked for.
_API_FIELDS = _FILING_FIELDS + list(_SOURCE_FIELDS.values())
# The columns of contributions.csv.
RAW_COLUMNS = _FILING_FIELDS + list(_SOURCE_FIELDS)
_REPLACED_COLUMNS = ["old_sub_id", "new_sub_id", "committee_id", "period", "transaction_id", "replaced_on"]
_EARMARKED_COLUMNS = ["committee_id", "committee_name", "candidate_name", "party", "office", "state", "district"]


# A pull cannot continue safely.
class PullError(RuntimeError):
    pass


# Check the committee and period, then pull new records.
def main() -> None:
    runs.set_up_logging()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("committee_id", help="FEC committee ID")
    period_help = "two-year transaction period; an odd year means the period it ends in (default: the current one)"
    parser.add_argument("--period", type=int, default=date.today().year, help=period_help)
    full_help = "read the whole period, to find filings the FEC re-issued or added late (default: from the last date)"
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true", help=full_help)
    mode.add_argument("--history-only", action="store_true", help="update only this committee's registry, no receipts")
    args = parser.parse_args()
    start = time.perf_counter()
    runs.read_env_file()
    committee_id = args.committee_id.strip().upper()
    period = args.period + args.period % 2
    scan = "full scan" if args.full else "new filings only"
    with runs.stop_on(PullError, ValueError):
        if args.history_only:
            refresh_committee_history(committee_id, period)
            return
        if committee_id not in committee_list.map_committee_names():
            raise PullError(f"{committee_id} is not in {runs.show_path(paths.COMMITTEES)}")
        logger.info("Pulling: %s, period %s, %s", committee_id, period, scan)
        pull_committee(committee_id, period, args.full)
        add_earmarked_committees()
    logger.info("Completed in %s. Next: python clean.py", runs.get_elapsed_text(start))


# Append new filings; a full scan drops replaced ones too.
def pull_committee(committee_id: str, period: int, full: bool) -> None:
    query = {
        "committee_id": committee_id,
        "two_year_transaction_period": period,
        "sort": "contribution_receipt_date",
        "per_page": PER_PAGE,
        "fields": ",".join(_API_FIELDS),
    }
    paths.RAW_FILINGS.parent.mkdir(parents=True, exist_ok=True)
    saved_dates = read_saved_dates(committee_id, period)
    known = set(saved_dates)
    since = {"min_date": max(saved_dates.values())} if saved_dates and not full else {}
    span = f"from {since['min_date']} on" if since else "the whole period"
    logger.info("%s filings of the period are saved; reading %s", f"{len(known):,}", span)
    new, current_ids, listed = _append_new_filings(iter_pages(query | since), known, f"{period}, {span}")
    logger.info("%s new filings saved; the other %s were saved before", f"{new:,}", f"{len(current_ids) - new:,}")
    if not full:
        _compare_counts(len(known), count_filings(query))
    elif listed and len(current_ids) == listed:
        drop_replaced(committee_id, period, current_ids)
    else:
        logger.warning(
            "The scan saw %s of %s filings: no saved filing was removed", f"{len(current_ids):,}", f"{listed:,}"
        )


# Return how many filings the FEC lists for a query.
def count_filings(query: dict) -> int:
    return fetch_page(BASE_URL, query | {"per_page": 1})["pagination"]["count"]


# Warn when the FEC lists another number than is saved.
def _compare_counts(saved: int, filings_in_period: int) -> None:
    if saved == filings_in_period:
        logger.info("The FEC lists %s filings, as many as are saved", f"{saved:,}")
        return
    logger.warning(
        "The FEC lists %s filings and %s are saved: run the same command with --full",
        f"{filings_in_period:,}",
        f"{saved:,}",
    )


# Return the saved filings of this committee and period, dated.
def read_saved_dates(committee_id: str, period: int) -> dict[str, str]:
    if not paths.RAW_FILINGS.exists() or paths.RAW_FILINGS.stat().st_size == 0:
        return {}
    with open(paths.RAW_FILINGS, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != RAW_COLUMNS:
            raise PullError(f"{paths.RAW_FILINGS.name} has other columns than a pulled row: {reader.fieldnames}")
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
        raise PullError(f"{paths.RAW_FILINGS.name} was cut by an interrupted run: delete {where} and pull again")


# Yield the saved rows of one committee and period.
def _select_period_rows(rows: Iterable[dict], committee_id: str, period: int) -> Iterator[dict]:
    period_text = str(period)
    for row in rows:
        if row["committee_id"] == committee_id and row["two_year_transaction_period"] == period_text:
            yield row


# Yield every page of one query, following the cursor.
def iter_pages(query: dict) -> Iterator[dict]:
    cursor, read = {}, 0
    while True:
        page = fetch_page(BASE_URL, query | cursor)
        yield page
        read += len(page["results"])
        cursor = page["pagination"].get("last_indexes")
        is_last = len(page["results"]) < PER_PAGE and read >= page["pagination"]["count"]
        if is_last or not page["results"] or not cursor:
            return


# Return the run's one session, holding the API key.
@cache
def open_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({"User-Agent": _USER_AGENT})
    session.params = {"api_key": runs.get_env("FEC_API_KEY", required=True)}
    return session


# Fetch one page, waiting and asking again on failure.
def fetch_page(url: str, query: dict) -> dict:
    attempt, started = 0, time.monotonic()
    while True:
        _wait_for_turn()
        response = None
        try:
            response = open_session().get(url, params=query, timeout=REQUEST_TIMEOUT)
            failure = f"HTTP {response.status_code}"
            if "OVER_RATE_LIMIT" in response.text:
                failure = "FEC rate limit"
            elif response.status_code not in _TEMPORARY_STATUSES:
                return _read_answer(response)
        except requests.exceptions.RequestException as error:
            failure = type(error).__name__
        attempt += 1
        delay = _get_retry_delay(attempt, response)
        waited = time.monotonic() - started
        if waited + delay > _MAX_TOTAL_WAIT:
            raise PullError(f"{failure}: the FEC did not answer after {waited / 60:.0f} minutes of waiting")
        logger.warning("%s; asking again in %.0fs (waiting for %.1f min)", failure, delay, waited / 60)
        time.sleep(delay)


# Keep requests as far apart as FEC_RPM asks.
def _wait_for_turn() -> None:
    global _last_request
    pause = 60 / int(runs.get_env("FEC_RPM", _REQUESTS_PER_MINUTE))
    time.sleep(max(0.0, _last_request + pause - time.monotonic()))
    _last_request = time.monotonic()


# Return the JSON of an answer; stop on a refusal.
def _read_answer(response: requests.Response) -> dict:
    if response.status_code == 403:
        raise PullError("The FEC refused the API key: it is invalid or expired")
    if not response.ok:
        raise PullError(f"The FEC refused the request: HTTP {response.status_code}")
    try:
        return response.json()
    except requests.exceptions.JSONDecodeError as error:
        raise PullError("The FEC answered with invalid JSON") from error


# Return how long to wait before asking again.
def _get_retry_delay(attempt: int, response: requests.Response | None) -> float:
    backoff = min(_LONGEST_RETRY_DELAY, 2 ** (attempt - 1))
    if response is None:
        return backoff
    try:
        return max(1.0, float(response.headers.get("Retry-After")))
    except (TypeError, ValueError):
        return backoff


# Append new filings; return counts and the IDs read.
def _append_new_filings(pages: Iterator[dict], known: set[str], label: str) -> tuple[int, set[str], int]:
    new, current_ids = 0, set()
    first = next(pages)
    listed = first["pagination"]["count"]
    with (
        open(paths.RAW_FILINGS, "a", newline="", encoding="utf-8") as handle,
        logging_redirect_tqdm(),
        tqdm(desc=label, total=listed, initial=len(first["results"]), bar_format=_PROGRESS_LINE) as progress,
    ):
        writer = csv.DictWriter(handle, fieldnames=RAW_COLUMNS, lineterminator="\n")
        if handle.tell() == 0:
            writer.writeheader()
        for page in chain([first], pages):
            listed = page["pagination"]["count"]
            for result in page["results"]:
                sub_id = str(result["sub_id"])
                current_ids.add(sub_id)
                if sub_id not in known:
                    known.add(sub_id)
                    writer.writerow(build_raw_row(sub_id, result))
                    new += 1
            handle.flush()
            progress.n, progress.total = len(current_ids), listed
            progress.set_postfix_str(f"{new:,} new")
    return new, current_ids, listed


# Build the raw row of one filing.
def build_raw_row(sub_id: str, result: dict) -> dict:
    filed_date = str(result.get("contribution_receipt_date") or "")
    return (
        {field: result.get(field) for field in _FILING_FIELDS}
        | {
            "sub_id": sub_id,
            "contribution_receipt_date": filed_date[:10] if filed_date.strip() else None,
            "contribution_receipt_amount": _read_amount(sub_id, result.get("contribution_receipt_amount")),
        }
        | {column: str(result.get(field) or "").strip().upper() for column, field in _SOURCE_FIELDS.items()}
    )


# Return a filed amount; stop on a non-number.
def _read_amount(sub_id: str, amount: object) -> Decimal:
    try:
        value = Decimal(str(amount).strip())
    except InvalidOperation as error:
        raise PullError(f"sub_id {sub_id} has the amount {amount!r}, not a number") from error
    if not value.is_finite():
        raise PullError(f"sub_id {sub_id} has the amount {amount!r}, not a number")
    return value


# Drop saved filings the FEC no longer lists.
def drop_replaced(committee_id: str, period: int, current_ids: set[str]) -> None:
    saved = files.read_rows(paths.RAW_FILINGS)
    in_period = list(_select_period_rows(saved, committee_id, period))
    successor = {row["transaction_id"]: row["sub_id"] for row in in_period if row["sub_id"] in current_ids}
    successor.pop("", None)
    gone = [row for row in in_period if row["sub_id"] not in current_ids]
    if not gone:
        return
    new_id_of = {row["sub_id"]: successor.get(row["transaction_id"], "") for row in gone}

    filed = {row["sub_id"]: {column: row[column] for column in _DONOR_BOXES} for row in in_period}
    amended = {old for old, new in new_id_of.items() if new and filed[old] != filed[new]}
    renamed = {old for old in amended if filed[old]["contributor_name"] != filed[new_id_of[old]]["contributor_name"]}
    _move_anchors({old: new for old, new in new_id_of.items() if new}, amended, renamed)
    _record_replaced(gone, new_id_of)
    files.write_rows_atomic(paths.RAW_FILINGS, RAW_COLUMNS, [row for row in saved if row["sub_id"] not in new_id_of])
    withdrawn = sum(1 for new in new_id_of.values() if not new)
    logger.info("Removed: %s filings the FEC re-issued, %s it no longer lists", len(gone) - withdrawn, withdrawn)


# Point rows at replacing filings; a renamed one joins nobody.
def _move_anchors(new_id_of: dict[str, str], amended: set[str], renamed: set[str]) -> None:
    for path in [*paths.RULE_FILE_PATHS, paths.DONOR_KEYS_CACHE]:
        if path == paths.COMMITTEE_RULES or not path.exists():
            continue
        rows = files.read_rows(path)
        moved = [
            (row, column) for row in rows for column in rules.RULE_SUB_ID_COLUMNS if row.get(column, "") in new_id_of
        ]
        for row, column in moved:
            old = row[column]
            row[column] = new_id_of[old]
            if old in renamed and row.get("action") == "merge_keys":
                row["review_status"] = "proposed"
            if old in amended and path != paths.DONOR_KEYS_CACHE:
                logger.warning("%s: the FEC changed the text of filing %s; read its row again", path.name, row[column])
        if moved:
            files.write_rows_atomic(path, list(rows[0]), rows)


# Add the dropped filings to replaced_filings.csv.
def _record_replaced(gone: list[dict], new_id_of: dict[str, str]) -> None:
    exists = paths.REPLACED_FILINGS.exists()
    recorded = {row["old_sub_id"] for row in files.read_rows(paths.REPLACED_FILINGS)} if exists else set()
    with open(paths.REPLACED_FILINGS, "a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=_REPLACED_COLUMNS, lineterminator="\n")
        if not exists:
            writer.writeheader()
        for row in gone:
            if row["sub_id"] not in recorded:
                writer.writerow(
                    {
                        "old_sub_id": row["sub_id"],
                        "new_sub_id": new_id_of[row["sub_id"]],
                        "committee_id": row["committee_id"],
                        "period": row["two_year_transaction_period"],
                        "transaction_id": row["transaction_id"],
                        "replaced_on": date.today().isoformat(),
                    }
                )


# Look up the campaigns of earmarked gifts not yet listed.
def add_earmarked_committees() -> None:
    path = paths.EARMARKED_COMMITTEES
    listed = files.read_rows(path) if path.exists() else []
    dated = {(row["contribution_receipt_date"], row["fec_receipt_text"]) for row in files.read_rows(paths.RAW_FILINGS)}
    earmarks = [receipts.read_earmark(text) for _, text in sorted(dated)]
    filed_names = {committee_id: name for committee_id, name in earmarks if name}
    known = {committee_id for committee_id, _ in earmarks} - {""}
    missing = sorted(known - {row["committee_id"] for row in listed})
    if not missing:
        return
    logger.info("Asking the FEC about %s campaigns not listed yet", len(missing))
    committees = look_up("committees", "committee_id", missing)
    candidate_of = {key: _choose_candidate_id(committee) for key, committee in committees.items()}
    candidates = look_up("candidates", "candidate_id", sorted(set(candidate_of.values()) - {""}))
    added = [
        _build_earmarked_row(
            key, filed_names.get(key, ""), committees.get(key, {}), candidates.get(candidate_of.get(key), {})
        )
        for key in missing
    ]
    rows = sorted([*listed, *added], key=lambda row: row["committee_id"])
    files.write_rows_atomic(path, _EARMARKED_COLUMNS, rows)
    logger.info("%s campaigns added to %s", len(added), path.name)


# Return the FEC's records of these IDs, by ID.
def look_up(kind: str, id_field: str, ids: list[str]) -> dict[str, dict]:
    found = {}
    for start in range(0, len(ids), _IDS_PER_LOOKUP):
        page = fetch_page(f"{_API_URL}{kind}/", {id_field: ids[start : start + _IDS_PER_LOOKUP], "per_page": PER_PAGE})
        found |= {record[id_field]: record for record in page["results"]}
    return found


# Return a campaign's candidate ID; '' for a party.
def _choose_candidate_id(committee: dict) -> str:
    ids = [] if committee.get("committee_type") in _PARTY_COMMITTEE_TYPES else committee.get("candidate_ids") or []
    of_office = [each for each in ids if each[0] == committee.get("committee_type")]
    candidates = of_office or ids
    return candidates[0] if len(candidates) == 1 else ""


# Build the row of one earmarked committee.
def _build_earmarked_row(committee_id: str, filed_name: str, committee: dict, candidate: dict) -> dict:
    return {
        "committee_id": committee_id,
        "committee_name": filed_name or text_tools.uppercase_text(committee.get("name") or ""),
        "candidate_name": text_tools.uppercase_text(candidate.get("name") or ""),
        "party": candidate.get("party") or committee.get("party") or "",
        "office": candidate.get("office") or "",
        "state": candidate.get("state") or "",
        "district": candidate.get("district") or "",
    }


# Refresh one committee cycle without touching raw receipts.
def refresh_committee_history(number: str, cycle: int) -> None:
    if not re.fullmatch(r"C[0-9]{8}", number):
        raise PullError("Expected a registered committee ID")
    url = f"{_API_URL}committee/{number}/history/"
    response = fetch_page(url, {"per_page": PER_PAGE})
    history = response["results"]
    if response.get("pagination", {}).get("pages", 1) > 1 or any(item["committee_id"] != number for item in history):
        raise PullError(f"Unexpected committee in history for {number}")
    existing = files.read_rows(paths.COMMITTEE_HISTORY)
    names = {r["payer_name"] for r in existing if r["committee_id"] == number and r["payer_name"]}
    if len(names) > 1:
        raise PullError(f"Review inconsistent payer names for {number}")
    period = [entry for entry in history if entry["cycle"] == cycle]
    if len(period) != 1:
        raise PullError(f"No unique registry entry for {number} in {cycle}")
    entry = period[0]
    candidates = look_up("candidates", "candidate_id", entry.get("candidate_ids") or [])
    payer_name = next(iter(names), "")
    new = build_history_row(entry, history, candidates, payer_name)
    retained = [r for r in existing if (r["committee_id"], r["election_cycle"]) != (number, str(cycle))]
    rows = sorted([*retained, new], key=lambda r: (r["committee_id"], r["election_cycle"]))
    files.write_rows_atomic(paths.COMMITTEE_HISTORY, list(new), rows)
    logger.info("Updated committee history for %s in %s", number, cycle)


# Link one candidate only within their office and cycle.
def build_history_row(entry: dict, history: list[dict], candidates: dict[str, dict], payer_name: str) -> dict:
    number, cycle = entry["committee_id"], entry["cycle"]
    office = entry["committee_type"]
    linked = [key for key in entry.get("candidate_ids") or [] if key[0] == office and office in ("H", "S", "P")]
    eligible = [key for key in linked if cycle in (candidates.get(key, {}).get("cycles") or [])]
    candidate_id = eligible[0] if len(eligible) == 1 and all(key in candidates for key in linked) else ""
    candidate = candidates.get(candidate_id, {})
    years, codes = candidate.get("election_years") or [], candidate.get("election_districts") or []
    districts = (
        {code for year, code in zip(years, codes, strict=False) if year == cycle} if len(years) == len(codes) else set()
    )
    party = entry.get("party") if office in ("H", "S", "P", *_PARTY_COMMITTEE_TYPES) else ""
    if candidate.get("party") not in (party, "UNK", None):
        party = ""
    if not entry.get("first_file_date") or not entry.get("last_file_date") or not entry.get("name"):
        raise PullError(f"Incomplete committee record for {number} in {cycle}")
    return {
        "committee_id": number,
        "election_cycle": str(cycle),
        "committee_name": entry["name"],
        "payer_name": payer_name,
        "known_names": "|".join(sorted({item["name"] for item in history if item.get("name")})),
        "first_filing": entry["first_file_date"],
        "last_filing": entry["last_file_date"],
        "candidate_id": candidate_id,
        "candidate_name": candidate.get("name", ""),
        "party": party or "",
        "office": candidate.get("office", ""),
        "state": candidate.get("state", ""),
        "district": next(iter(districts)) if len(districts) == 1 else "",
        "source": f"https://www.fec.gov/data/committee/{number}/?cycle={cycle}",
        "registry_basis": "history",
    }
