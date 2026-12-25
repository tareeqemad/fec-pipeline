"""What every command shares: log, settings, input checks."""

import contextlib
import logging
import os
import sys
import time
from collections.abc import Iterable, Iterator
from functools import cache
from pathlib import Path

from fec.shared import paths

logger = logging.getLogger(__name__)


# Write the level before a warning or an error.
class _LevelFormatter(logging.Formatter):
    # Return the message, after its level when it warns.
    def format(self, record: logging.LogRecord) -> str:
        message = super().format(record)
        return message if record.levelno < logging.WARNING else f"{record.levelname}: {message}"


# Send every log message to the console, once.
@cache
def set_up_logging() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(_LevelFormatter("%(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(console)


# Log an error of these kinds and exit the command.
@contextlib.contextmanager
def stop_on(*errors: type[Exception]) -> Iterator[None]:
    try:
        yield
    except errors as error:
        logger.error("%s", error)
        raise SystemExit(1) from error


# Load .env without replacing existing environment variables.
def read_env_file() -> None:
    path = paths.ENV_FILE
    if not path.exists():
        logger.warning(".env not found at %s - using environment variables only", path)
        return

    with open(path, encoding="utf-8-sig") as handle:
        for line in handle:
            setting = line.strip()
            if not setting or setting.startswith("#") or "=" not in setting:
                continue
            key, _, value = setting.partition("=")
            key = key.strip()
            value = value.strip().strip("'\"")
            if key and key not in os.environ:
                os.environ[key] = value


# Read a setting; stop when a required one is missing.
def get_env(key: str, default: str | None = None, required: bool = False) -> str | None:
    value = os.environ.get(key, default)
    if required and not value:
        raise ValueError(f"The setting {key} is not set: add it to .env or export it")
    return value


# Return the minutes and seconds since start.
def get_elapsed_text(start: float) -> str:
    minutes, seconds = divmod(round(time.perf_counter() - start), 60)
    return f"{minutes}m {seconds:02d}s"


# Return a path from the project folder, for a message.
def show_path(path: Path) -> str:
    return path.relative_to(paths.PROJECT_ROOT).as_posix()


# Stop when a file an earlier command writes is missing.
def check_file(path: Path, written_by: str) -> None:
    if not path.exists():
        raise ValueError(f"{show_path(path)} is missing: run python {written_by} first")


# Stop when a column the command reads is missing.
def check_columns(path: Path, columns: Iterable[str], expected: Iterable[str]) -> None:
    found = set(columns)
    missing = [column for column in expected if column not in found]
    if missing:
        raise ValueError(f"{show_path(path)} lacks the columns {', '.join(missing)}: run the steps before again")
