"""Own code is imported as modules, at the top."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OWN_PACKAGES = ("fec", "tests")


def _python_files() -> list[Path]:
    """Return the root commands, fec/ and tests/ Python files."""
    return sorted([*ROOT.glob("*.py"), *ROOT.glob("fec/**/*.py"), *ROOT.glob("tests/**/*.py")])


def _is_module(dotted: str) -> bool:
    """Say whether a dotted name is a file or package."""
    path = ROOT.joinpath(*dotted.split("."))
    return path.with_suffix(".py").exists() or (path / "__init__.py").exists()


def _import_problems(path: Path) -> list[str]:
    """List own imports that bring a name, not a module."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    top_level = set(map(id, tree.body))
    problems = []
    for node in ast.walk(tree):
        own = isinstance(node, ast.ImportFrom) and (node.module or "").startswith(OWN_PACKAGES)
        if isinstance(node, ast.Import) and any(alias.name.startswith(OWN_PACKAGES) for alias in node.names):
            problems.append(f"{path.relative_to(ROOT)}:{node.lineno}: write `from package import module`")
        if not own:
            continue
        if id(node) not in top_level:
            problems.append(f"{path.relative_to(ROOT)}:{node.lineno}: import inside a function")
        problems.extend(
            f"{path.relative_to(ROOT)}:{node.lineno}: {alias.name} is not imported as a module"
            for alias in node.names
            if alias.asname or not _is_module(f"{node.module}.{alias.name}")
        )
    return problems


def test_own_code_is_imported_as_modules_at_the_top():
    problems = [problem for path in _python_files() for problem in _import_problems(path)]
    assert not problems, "\n".join(problems)
