"""Finish interrupted filing publications before accepting another scan."""

import hashlib
import json
import tempfile
from pathlib import Path

from fec import common, paths


def _pending() -> Path:
    """Locate the current publication journal."""
    return paths.RAW_FILINGS.with_name(".pull-pending.tmp")


def require_complete() -> None:
    """Stop readers until an interrupted publication finishes."""
    if _pending().exists():
        raise ValueError("Incomplete filing publication. Retry pull.py before reading pipeline data.")


def _digest(path: Path) -> str | None:
    """Identify a staged or published file."""
    if not path.exists():
        return None
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def publish(files: dict[Path, tuple[list[str], list[dict]]]) -> None:
    """Stage all outputs before publishing any of them."""
    pending = _pending()
    with tempfile.TemporaryDirectory(prefix=".pull-stage-", suffix=".tmp", dir=pending.parent) as directory:
        stage = Path(directory)
        manifest = {}
        for path, (columns, rows) in files.items():
            staged = stage / path.name
            common.write_rows_atomic(staged, columns, rows)
            manifest[path.name] = [_digest(path), _digest(staged)]
        (stage / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        stage.rename(pending)
    recover(list(files))


def recover(targets: list[Path]) -> None:
    """Replay pending replacements, preserving any unexpected local edits."""
    pending = _pending()
    if not pending.exists():
        return
    destinations = {path.name: path for path in targets}
    journal = pending / "manifest.json"
    manifest = json.loads(journal.read_text(encoding="utf-8"))
    for name, (original, expected) in manifest.items():
        if name not in destinations:
            raise ValueError(f"Unknown pending pull file {name}")
        target = destinations[name]
        staged = pending / name
        if staged.exists():
            if _digest(target) != original or _digest(staged) != expected:
                raise ValueError(f"File changed during interrupted pull: {name}")
            staged.replace(target)
        elif _digest(target) != expected:
            raise ValueError(f"Missing or modified published file: {name}")
    with tempfile.TemporaryDirectory(prefix=".pull-stage-", suffix=".tmp", dir=pending.parent) as directory:
        pending.rename(Path(directory) / "completed")
