"""One short comment above every function, none inside it."""

import ast
import io
import tokenize
from pathlib import Path

from tests import source_files

MAX_WORDS = 10


# Return every function and class of a module.
def _definitions(tree: ast.Module) -> list[ast.AST]:
    kinds = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    return [node for node in ast.walk(tree) if isinstance(node, kinds)]


# List the files, functions and classes described in another way.
def _description_problems(path: Path, text: str, tree: ast.Module) -> list[str]:
    where = path.relative_to(source_files.ROOT)
    first_line = ast.get_docstring(tree, clean=False) or ""
    problems = [] if first_line and _is_short(first_line) else [f"{where}: module docstring"]
    lines = text.splitlines()
    for node in _definitions(tree):
        top = min([node.lineno, *(decorator.lineno for decorator in node.decorator_list)])
        above = lines[top - 2].strip() if top > 1 else ""
        a_test = where.parts[0] == "tests" and node.name.startswith("test_")
        described = above.startswith("# ") and _is_short(above.removeprefix("# "))
        if ast.get_docstring(node) is not None or not (described or a_test):
            problems.append(f"{where}:{node.lineno}: {node.name}")
    return problems


# Say whether a description is one line of ten words.
def _is_short(description: str) -> bool:
    return "\n" not in description and len(description.split()) <= MAX_WORDS


# List comments inside a function or longer than one line.
def _comment_problems(path: Path, text: str, tree: ast.Module) -> list[str]:
    where = path.relative_to(source_files.ROOT)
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


def test_one_short_comment_is_above_each_function_and_none_inside():
    problems = []
    for path in source_files.python_files():
        text = path.read_text(encoding="utf-8")
        if not text.strip():
            continue
        tree = ast.parse(text)
        problems += _description_problems(path, text, tree) + _comment_problems(path, text, tree)
    assert not problems, "\n".join(problems)
