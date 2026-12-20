"""Project sources covered by the code checks."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


# Return the root commands, fec/ and tests/ Python files.
def python_files() -> list[Path]:
    return sorted([*ROOT.glob("*.py"), *ROOT.glob("fec/**/*.py"), *ROOT.glob("tests/**/*.py")])
