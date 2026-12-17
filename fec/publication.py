"""Finish interrupted filing publications before accepting another scan."""

import hashlib
import json
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from fec import common, paths


def _pending() -> Path:
    """Locate the current publication journal."""
    return paths.RAW_FILINGS.with_name(".pull-pending.tmp")


def _clean_pending() -> Path:
    """Keep clean and pull retries separate."""
    return paths.RAW_FILINGS.with_name(".clean-pending.tmp")


def require_clean_complete() -> None:
    """Keep pull from updating keys while clean has pending replacements."""
    if _clean_pending().exists():
        raise ValueError("Incomplete clean publication. Retry clean.py before reading pipeline data.")


def require_complete() -> None:
    """Stop readers until an interrupted publication finishes."""
    require_clean_complete()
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
    with _stage(list(files), _pending()) as staged:
        for path, (columns, rows) in files.items():
            common.write_rows_atomic(staged[path], columns, rows)
    recover(list(files))


def recover(targets: list[Path]) -> None:
    """Finish any pending pull before another scan."""
    require_clean_complete()
    _recover(targets, _pending())


def recover_clean(targets: list[Path]) -> None:
    """Finish pending clean outputs before reading earlier donor keys."""
    _recover(targets, _clean_pending())


@contextmanager
def stage_clean(targets: list[Path]) -> Iterator[dict[Path, Path]]:
    """Publish clean outputs together after all CSV writes succeed."""
    with _stage(targets, _clean_pending()) as staged:
        yield staged
    recover_clean(targets)


@contextmanager
def _stage(targets: list[Path], pending: Path) -> Iterator[dict[Path, Path]]:
    """Keep all destinations unchanged until the journal is ready."""
    require_complete()
    if len({path.name for path in targets}) != len(targets):
        raise ValueError("Publication requires distinct filenames")
    for path in targets:
        path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=pending.stem + "-", suffix=".tmp", dir=pending.parent) as directory:
        stage = Path(directory)
        staged = {path: stage / path.name for path in targets}
        yield staged
        manifest = {}
        for path, source in staged.items():
            if not source.is_file():
                raise ValueError(f"Missing staged file: {source.name}")
            manifest[path.name] = [_digest(path), _digest(source)]
        (stage / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        stage.rename(pending)


def _recover(targets: list[Path], pending: Path) -> None:
    """Replay pending replacements, preserving any unexpected local edits."""
    if not pending.exists():
        return
    destinations = {path.name: path for path in targets}
    journal = pending / "manifest.json"
    manifest = json.loads(journal.read_text(encoding="utf-8"))
    if pending == _clean_pending() and set(manifest) != set(destinations):
        raise ValueError("Unexpected clean publication targets")
    for name, (original, expected) in manifest.items():
        if name not in destinations:
            raise ValueError(f"Unknown pending publication file {name}")
        target = destinations[name]
        staged = pending / name
        if staged.exists():
            if _digest(target) != original or _digest(staged) != expected:
                raise ValueError(f"File changed during interrupted publication: {name}")
            staged.replace(target)
        elif _digest(target) != expected:
            raise ValueError(f"Missing or modified published file: {name}")
    with tempfile.TemporaryDirectory(prefix=pending.stem + "-", suffix=".tmp", dir=pending.parent) as directory:
        pending.rename(Path(directory) / "completed")
