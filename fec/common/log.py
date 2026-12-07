"""Console messages."""

import io
import logging
import sys

_CONFIGURED = False


def setup_logging() -> None:
    """Send every message, as written, to the console; set up once."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    # force UTF-8 on Windows: cp1256/cp1252 can't encode some log characters
    if sys.platform == "win32":
        console_stream = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    else:
        console_stream = sys.stdout
    console = logging.StreamHandler(console_stream)
    console.setFormatter(logging.Formatter("%(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(console)

    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    """Set up logging when needed and return the module logger."""
    if not _CONFIGURED:
        setup_logging()
    return logging.getLogger(name)
