"""Project sources covered by the code checks."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def python_files() -> list[Path]:
    """Return the root commands, fec/ and tests/ Python files."""
    return sorted([*ROOT.glob("*.py"), *ROOT.glob("fec/**/*.py"), *ROOT.glob("tests/**/*.py")])
