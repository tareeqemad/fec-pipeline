"""A name only its file uses starts with an underscore."""

import ast
import re
from pathlib import Path

from tests import source_files

# Python and every command use these two names.
KEPT = {"main", "logger"}


# List the names a module defines at its top level.
def _own_names(path: Path) -> list[str]:
    names = []
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.FunctionDef | ast.ClassDef):
            names.append(node.name)
        elif isinstance(node, ast.Assign):
            names.extend(target.id for target in node.targets if isinstance(target, ast.Name))
    return names


# Return the names other files take from a module.
def _names_taken(module: str, texts: list[str]) -> set[str]:
    pattern = re.compile(rf'\b{module}(?:\.|, ")(\w+)')
    return {name for text in texts for name in pattern.findall(text)}


def test_a_name_starts_with_an_underscore_when_only_its_file_uses_it():
    texts = {path: path.read_text(encoding="utf-8") for path in source_files.python_files()}
    problems = []
    for path in texts:
        if path.parts[-3:-1] == ("fec", "shared") and path.stem == "paths":
            continue
        if "fec" not in path.relative_to(source_files.ROOT).parts[:-1]:
            continue
        taken = _names_taken(path.stem, [text for other, text in texts.items() if other != path])
        problems.extend(
            f"{path.relative_to(source_files.ROOT)}: {name}"
            for name in _own_names(path)
            if name not in KEPT and name.startswith("_") == (name in taken)
        )
    assert not problems, "\n".join(problems)
