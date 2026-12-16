"""Docstrings stay one short line; no comment inside a function."""

import ast
import io
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_WORDS = 10


def _python_files() -> list[Path]:
    """Return the root commands, fec/ and tests/ Python files."""
    return sorted([*ROOT.glob("*.py"), *ROOT.glob("fec/**/*.py"), *ROOT.glob("tests/**/*.py")])


def _is_short(docstring: str | None) -> bool:
    """Say whether a docstring is one line of ten words."""
    return docstring is not None and "\n" not in docstring and len(docstring.split()) <= MAX_WORDS


def _definitions(tree: ast.Module) -> list[ast.AST]:
    """Return every function and class of a module."""
    kinds = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    return [node for node in ast.walk(tree) if isinstance(node, kinds)]


def _docstring_problems(path: Path, tree: ast.Module) -> list[str]:
    """List the module, function and class docstrings breaking the rule."""
    where = path.relative_to(ROOT)
    problems = [] if _is_short(ast.get_docstring(tree, clean=False)) else [f"{where}: module docstring"]
    for node in _definitions(tree):
        docstring = ast.get_docstring(node, clean=False)
        a_test = where.parts[0] == "tests" and node.name.startswith("test_")
        if (docstring is not None or not a_test) and not _is_short(docstring):
            problems.append(f"{where}:{node.lineno}: {node.name}")
    return problems


def _comment_problems(path: Path, text: str, tree: ast.Module) -> list[str]:
    """List comments inside a function or longer than one line."""
    where = path.relative_to(ROOT)
    bodies = [(node.lineno, node.end_lineno) for node in _definitions(tree) if not isinstance(node, ast.ClassDef)]
    tokens = tokenize.generate_tokens(io.StringIO(text).readline)
    comments = [token for token in tokens if token.type == tokenize.COMMENT]
    whole_lines = {token.start[0] for token in comments if token.line.lstrip().startswith("#")}
    problems = []
    for token in comments:
        line = token.start[0]
        if line == 1 and token.string.startswith("#!"):
            continue
        inside = any(start <= line <= end for start, end in bodies)
        too_long = len(token.string.lstrip("#").split()) > MAX_WORDS or {line - 1, line} <= whole_lines
        if inside or too_long:
            problems.append(f"{where}:{line}: {token.string}")
    return problems


def test_every_docstring_is_one_short_line_and_no_function_holds_a_comment():
    problems = []
    for path in _python_files():
        text = path.read_text(encoding="utf-8")
        if not text.strip():
            continue
        tree = ast.parse(text)
        problems += _docstring_problems(path, tree) + _comment_problems(path, text, tree)
    assert not problems, "\n".join(problems)
