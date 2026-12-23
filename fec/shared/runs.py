"""What every command shares: log, settings, input checks."""

import contextlib
import logging
import os
import sys
import time
from collections.abc import Iterable, Iterator
from functools import cache

from fec.shared import filing_columns, paths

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


# Log invalid input and exit the command.
@contextlib.contextmanager
def stop_on_value_error() -> Iterator[None]:
    try:
        yield
    except ValueError as error:
        logger.error("%s", error)
        raise SystemExit(1) from error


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


# Return the minutes and seconds since start.
def get_elapsed_text(start: float) -> str:
    minutes, seconds = divmod(round(time.perf_counter() - start), 60)
    return f"{minutes}m {seconds:02d}s"


# Stop the command when a column it reads is missing.
def check_input(command: str, columns: Iterable[str], expected: Iterable[str] = filing_columns.CLEANED_COLUMNS) -> None:
    found = set(columns)
    missing = [column for column in expected if column not in found]
    if missing:
        logger.error("%s needs columns %s; run the steps before it again", command, ", ".join(missing))
        raise SystemExit(1)
