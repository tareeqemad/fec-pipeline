"""Read and write the CSV and JSON files."""

import contextlib
import csv
import json
import logging
import os
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, TextIO

import pandas as pd

logger = logging.getLogger(__name__)

# Allow short Windows file locks to clear.
REPLACE_ATTEMPTS = 10
REPLACE_WAIT_SECONDS = 0.5


# Read a CSV file into a list of row dicts.
def read_rows(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


# Read a CSV: every cell text, a blank cell ''.
def read_text_csv(path: str | Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False)


# Open a temporary file that replaces the target once whole.
@contextlib.contextmanager
def _open_atomic(path: str | Path) -> Iterator[TextIO]:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    try:
        with open(temporary, "w", newline="", encoding="utf-8") as handle:
            yield handle
        _replace_file(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


# Replace the target after lock retries; on failure keep it.
def _replace_file(temporary: Path, target: Path) -> None:
    for attempt in range(REPLACE_ATTEMPTS):
        try:
            os.replace(temporary, target)
            return
        except PermissionError:
            if attempt + 1 < REPLACE_ATTEMPTS:
                time.sleep(REPLACE_WAIT_SECONDS)
    logger.error(
        "%s is open in another program (Excel, an editor, a viewer or a sync tool); "
        "close it and run the same command again. The file was left as it was.",
        target,
    )
    raise SystemExit(1)


# Write UTF-8 JSON safely.
def write_json_atomic(path: str | Path, data: Any) -> None:
    with _open_atomic(path) as handle:
        json.dump(data, handle, ensure_ascii=False)


# Write a frame as CSV safely.
def write_csv_atomic(df: pd.DataFrame, path: str | Path) -> None:
    with _open_atomic(path) as handle:
        df.to_csv(handle, index=False, lineterminator="\n")


# Write rows as CSV safely.
def write_rows_atomic(path: Path, columns: list[str], rows: list[dict]) -> None:
    with _open_atomic(path) as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
