"""Own code is imported as modules, at the top, downwards."""

import ast
from pathlib import Path

from tests import source_files

OWN_PACKAGES = ("fec", "tests")
# The folders of fec each folder may import from.
MAY_IMPORT = {
    "shared": {"shared"},
    "cleaning": {"shared", "cleaning"},
    "matching": {"shared", "cleaning", "matching"},
    "geocoding": {"shared", "cleaning", "matching", "geocoding"},
    "database": {"shared", "database"},
}


# Say whether a dotted name is a file or package.
def _is_module(dotted: str) -> bool:
    path = source_files.ROOT.joinpath(*dotted.split("."))
    return path.with_suffix(".py").exists() or (path / "__init__.py").exists()


# List own imports that bring a name, not a module.
def _import_problems(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    top_level = set(map(id, tree.body))
    problems = []
    for node in ast.walk(tree):
        own = isinstance(node, ast.ImportFrom) and (node.module or "").startswith(OWN_PACKAGES)
        if isinstance(node, ast.Import) and any(alias.name.startswith(OWN_PACKAGES) for alias in node.names):
            problems.append(f"{path.relative_to(source_files.ROOT)}:{node.lineno}: write `from package import module`")
        if not own:
            continue
        if id(node) not in top_level:
            problems.append(f"{path.relative_to(source_files.ROOT)}:{node.lineno}: import inside a function")
        problems.extend(
            f"{path.relative_to(source_files.ROOT)}:{node.lineno}: {alias.name} is not imported as a module"
            for alias in node.names
            if alias.asname or not _is_module(f"{node.module}.{alias.name}")
        )
    return problems


# List imports that go up, or reach a command.
def _direction_problems(path: Path) -> list[str]:
    inside = path.relative_to(source_files.ROOT).parts
    if inside[0] != "fec":
        return []
    allowed = MAY_IMPORT[inside[1]] if len(inside) > 2 else set(MAY_IMPORT)
    problems = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        package, _, folder = (getattr(node, "module", None) or "").partition(".")
        if isinstance(node, ast.ImportFrom) and package == "fec" and folder not in allowed:
            names = ", ".join(alias.name for alias in node.names)
            problems.append(f"{'/'.join(inside)}:{node.lineno}: may not import {names} from {node.module}")
    return problems


def test_own_code_is_imported_as_modules_at_the_top():
    files = source_files.python_files()
    problems = [problem for path in files for problem in _import_problems(path) + _direction_problems(path)]
    assert not problems, "\n".join(problems)
