"""T-006 invariants: integer money, sourced parameters, real registry ids, no adverse tools.

no-float-money    AGENTS.md rule 5. Money code never makes a float or divides money with `/`.
params-sources    AGENTS.md rule 3. Every parameter value names its source document, which is
                  in the repo with the recorded sha256; regulatory values quote the registry.
registry-ids      Every registry id the engine cites exists in regs/registry.yaml.
no-adverse-tools  AGENTS.md rule 6. No function can lower a benefit, create a debt or close a
                  case, and no API route except /api/calc and /api/ask (both compute and store
                  nothing) accepts a write.
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import yaml

from tools.params.validate import validate_params
from tools.verify.checks import Violation

MONEY_CODE = ("engine/recount_engine", "lookback", "api")
ENGINE_CODE = "engine/recount_engine"
ADVERSE_CODE = ("lookback", "api", "factory")
FORBIDDEN_ENGINE_MODULES = frozenset({"math", "decimal"})
REGISTRY_ID = re.compile(r"REG-\S*")

ADVERSE_VERBS = (
    "reduce|lower|cut|decrease|terminate|close|suspend|claim|recoup|recover|offset|deny|create|"
    "garnish|collect|disqualify"
)
ADVERSE_OBJECTS = "benefits?|allotments?|cases?|households?|debts?|claims?|overpayments?"
# A verb and an adverse object in the same name, in that order: reduce_benefit, CreateDebt,
# close_the_case. Ordinary names such as reduce_lines or closed do not match.
ADVERSE_NAME = re.compile(
    rf"(?:^|_)(?:{ADVERSE_VERBS})(?:_[a-z0-9]+)*?_(?:{ADVERSE_OBJECTS})(?:_|$)"
)
ADVERSE_NOUNS = (
    "reductions?|lowering|cuts?|decreases?|terminations?|closures?|closings?|suspensions?|"
    "denials?|recoupments?|recover(?:y|ies)|offsets?|garnishments?|collections?|"
    "disqualifications?"
)
# The noun form, object first: benefit_reduction, CaseClosure, household_termination.
ADVERSE_NOUN_NAME = re.compile(
    rf"(?:^|_)(?:{ADVERSE_OBJECTS})(?:_[a-z0-9]+)*?_(?:{ADVERSE_NOUNS})(?:_|$)"
)
WRITE_METHODS = frozenset({"post", "put", "patch", "delete"})
ALLOWED_WRITES = frozenset(
    {
        ("POST", "/api/calc"),
        # Ask Recount (T-033): runs the calculator and returns a checked explanation. It stores
        # nothing and changes nothing; POST only because the question and household are a body.
        ("POST", "/api/ask"),
    }
)


def _snake(name: str) -> str:
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).lower()


def _python_files(root: Path, folders: tuple[str, ...]) -> Iterator[tuple[str, Path]]:
    for folder in folders:
        base = root / folder
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.py")):
            if "__pycache__" not in path.parts:
                yield path.relative_to(root).as_posix(), path


def _parse(rel: str, path: Path, check: str) -> ast.Module | Violation:
    try:
        return ast.parse(path.read_text(encoding="utf-8"), filename=rel)
    except (SyntaxError, UnicodeDecodeError, ValueError) as exc:
        return Violation(check, rel, getattr(exc, "lineno", 0) or 0, f"cannot be parsed: {exc}")


# ---- no-float-money -------------------------------------------------------------------------


def _is_money(node: ast.AST) -> bool:
    """A number, or any expression built from a value that holds cents."""
    if isinstance(node, ast.Constant):
        return isinstance(node.value, int | float) and not isinstance(node.value, bool)
    if isinstance(node, ast.Name):
        return node.id.endswith("_cents") or node.id == "cents"
    if isinstance(node, ast.Attribute):
        return node.attr.endswith("_cents") or node.attr == "cents"
    if isinstance(node, ast.Subscript):
        key = node.slice
        if isinstance(key, ast.Constant) and isinstance(key.value, str):
            return key.value.endswith("_cents") or key.value == "cents"
        return _is_money(node.value)
    if isinstance(node, ast.UnaryOp):
        return _is_money(node.operand)
    if isinstance(node, ast.BinOp):
        return _is_money(node.left) or _is_money(node.right)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return node.func.id in {"int", "sum", "abs", "min", "max"} and any(
            _is_money(a) for a in node.args
        )
    return False


PATH_WORDS = ("dir", "path", "root", "folder", "file")


def _is_path(node: ast.AST) -> bool:
    """The left side of a `/` that joins paths: Path(...), a *_dir/*_path name, .parent, ..."""
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Name):
            return func.id in {"Path", "PurePath", "PurePosixPath"}
        return isinstance(func, ast.Attribute) and _is_path(func.value)
    if isinstance(node, ast.Name):
        return any(word in node.id.lower() for word in PATH_WORDS)
    if isinstance(node, ast.Attribute):
        return node.attr in {"parent", "parents"} or any(
            word in node.attr.lower() for word in PATH_WORDS
        )
    if isinstance(node, ast.Subscript):
        return _is_path(node.value)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return _is_path(node.left)
    return False


def check_no_float_money(root: Path) -> list[Violation]:
    name = "no-float-money"
    violations: list[Violation] = []
    for rel, path in _python_files(root, MONEY_CODE):
        tree = _parse(rel, path, name)
        if isinstance(tree, Violation):
            violations.append(tree)
            continue
        in_engine = rel.startswith(ENGINE_CODE + "/")

        def add(node: ast.AST, message: str, rel: str = rel) -> None:
            violations.append(Violation(name, rel, getattr(node, "lineno", 0), message))

        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, float):
                add(node, f"float literal {node.value!r}")
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id in {"float", "round"}:
                    add(
                        node,
                        f"{node.func.id}(...) call: money is integer cents with named rounding",
                    )
            elif isinstance(node, ast.BinOp | ast.AugAssign) and isinstance(node.op, ast.Div):
                operands = (
                    [node.left, node.right]
                    if isinstance(node, ast.BinOp)
                    else [node.target, node.value]
                )
                # In the engine every `/` must be a path join; elsewhere, no `/` may touch money.
                if in_engine:
                    bad = not _is_path(operands[0])
                else:
                    bad = any(_is_money(o) for o in operands)
                if bad:
                    add(node, "true division of money: use integer division or an Exact fraction")
            elif in_engine and isinstance(node, ast.Import | ast.ImportFrom):
                modules = (
                    [a.name for a in node.names]
                    if isinstance(node, ast.Import)
                    else [node.module or ""]
                )
                for module in modules:
                    if module.split(".")[0] in FORBIDDEN_ENGINE_MODULES:
                        add(
                            node,
                            f"the engine may not import {module} (floats and decimal rounding)",
                        )
    return violations


# ---- registry-ids ---------------------------------------------------------------------------


def _registry(root: Path) -> dict[str, dict[str, Any]]:
    data = yaml.safe_load((root / "regs" / "registry.yaml").read_text(encoding="utf-8"))
    return {entry["id"]: entry for entry in data["entries"]}


def check_registry_ids(root: Path) -> list[Violation]:
    """Every string in the engine that starts with REG- must be, exactly, a registry id."""
    name = "registry-ids"
    try:
        known = _registry(root)
    except (OSError, yaml.YAMLError, KeyError, TypeError) as exc:
        return [Violation(name, "regs/registry.yaml", 0, f"cannot be read: {exc}")]
    violations: list[Violation] = []
    for rel, path in _python_files(root, (ENGINE_CODE,)):
        tree = _parse(rel, path, name)
        if isinstance(tree, Violation):
            violations.append(tree)
            continue
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
                continue
            if node.value.startswith("REG-") and node.value not in known:
                violations.append(
                    Violation(name, rel, node.lineno, f"{node.value} is not in regs/registry.yaml")
                )
    return violations


# ---- no-adverse-tools -----------------------------------------------------------------------


ROUTE_FACTORIES = frozenset({"api_route", "add_api_route", "add_route", "route"})


def _string(node: ast.expr | None) -> str:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else "?"


def _routes(call: ast.Call) -> list[tuple[str, str]]:
    """The write routes a decorator or registration call declares: (METHOD, path)."""
    if not isinstance(call.func, ast.Attribute):
        return []
    attr = call.func.attr
    path = _string(call.args[0] if call.args else None)
    for keyword in call.keywords:
        if keyword.arg == "path":
            path = _string(keyword.value)
    if attr in WRITE_METHODS:
        return [(attr.upper(), path)]
    if attr not in ROUTE_FACTORIES:
        return []
    methods = next((k.value for k in call.keywords if k.arg == "methods"), None)
    if methods is None:
        return []  # FastAPI and Starlette default to GET
    if not isinstance(methods, ast.List | ast.Tuple | ast.Set):
        return [("UNKNOWN", path)]  # methods computed at run time: cannot be shown to be safe
    found = []
    for element in methods.elts:
        method = _string(element).upper()
        if method not in {"GET", "HEAD", "OPTIONS"}:
            found.append((method, path))
    return found


def check_no_adverse_tools(root: Path) -> list[Violation]:
    name = "no-adverse-tools"
    violations: list[Violation] = []
    for rel, path in _python_files(root, ADVERSE_CODE):
        tree = _parse(rel, path, name)
        if isinstance(tree, Violation):
            violations.append(tree)
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                continue
            snake = _snake(node.name)
            if ADVERSE_NAME.search(snake) or ADVERSE_NOUN_NAME.search(snake):
                violations.append(
                    Violation(name, rel, node.lineno, f"adverse action name {node.name!r}")
                )
        for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
            for method, route in _routes(call):
                if (method, route) not in ALLOWED_WRITES:
                    violations.append(
                        Violation(name, rel, call.lineno, f"write route {method} {route}")
                    )
    return violations


# ---- params-sources -------------------------------------------------------------------------


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _section_sources(data: dict[str, Any]) -> Iterator[tuple[str, Any]]:
    """(where, source) for every section that holds values; a missing source yields None."""
    for key, value in data.items():
        if key == "sources" or not isinstance(value, dict):
            continue
        if "source" in value:
            yield key, value["source"]
            continue
        for child, part in value.items():
            if part is None:
                continue  # an explicitly absent table (allowed only where the schema says so)
            yield f"{key}.{child}", part.get("source") if isinstance(part, dict) else None


def _inside(root: Path, rel: str) -> Path | None:
    """The file `rel` names, only if it is a relative path to a regular file inside the repo."""
    candidate = Path(rel)
    if not rel or candidate.is_absolute() or ".." in candidate.parts:
        return None
    path = root / candidate
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        return None
    if path.is_symlink() or not resolved.is_file() or not resolved.is_relative_to(root.resolve()):
        return None
    return resolved


def check_params_sources(root: Path) -> list[Violation]:
    name = "params-sources"
    params = root / "engine" / "params"
    violations: list[Violation] = []

    def add(rel: str, message: str) -> None:
        violations.append(Violation(name, rel, 0, message))

    files = sorted(params.glob("fy*.json"))
    if not files:
        add("engine/params", "no fiscal-year parameter files")
    for path in files:
        rel = path.relative_to(root).as_posix()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            add(rel, f"cannot be read: {exc}")
            continue
        for problem in validate_params(data):
            add(rel, problem)
        if not isinstance(data, dict):
            continue
        sources = data.get("sources")
        if not isinstance(sources, dict):
            add(rel, "has no sources table")
            sources = {}
        for source_id, source in sources.items():
            if not isinstance(source, dict):
                add(rel, f"source {source_id}: is not a record")
                continue
            document = _inside(root, str(source.get("file") or ""))
            if document is None:
                add(rel, f"source {source_id}: {source.get('file')!r} is not a file in the repo")
            elif _sha256(document) != source.get("sha256"):
                add(rel, f"source {source_id}: {source['file']} does not match its recorded sha256")
        for where, source in _section_sources(data):
            source_id = source.get("source_id") if isinstance(source, dict) else None
            if source_id is None:
                add(rel, f"{where} names no source")
            elif source_id not in sources:
                add(rel, f"{where} cites {source_id}, which is not in this file's sources")

    regulatory = params / "regulatory.json"
    rel = regulatory.relative_to(root).as_posix()
    try:
        values = json.loads(regulatory.read_text(encoding="utf-8"))["values"]
        registry = _registry(root)
        if not isinstance(values, dict):
            raise TypeError("values is not a mapping")
    except (OSError, UnicodeDecodeError, ValueError, KeyError, TypeError, yaml.YAMLError) as exc:
        add(rel, f"cannot be checked: {exc}")
        return violations
    for key, value in values.items():
        if not isinstance(value, dict):
            add(rel, f"{key}: is not a record")
            continue
        excerpt = registry.get(str(value.get("excerpt_id")))
        quote = value.get("quote")
        if excerpt is None:
            add(rel, f"{key} cites {value.get('excerpt_id')!r}, which is not in the registry")
        elif not isinstance(quote, str) or not quote or quote not in str(excerpt.get("text")):
            add(rel, f"{key}: its quote is not verbatim in {value['excerpt_id']}")
        if isinstance(value.get("value"), float):
            add(rel, f"{key}: {value['value']!r} is a float")
    return violations
