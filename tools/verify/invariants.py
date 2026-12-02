"""T-006 invariants: integer money, sourced parameters, real registry ids, no adverse tools.

no-float-money    AGENTS.md rule 5. Money code never makes a float or divides money with `/`.
params-sources    AGENTS.md rule 3. Every parameter value names its source document, which is
                  in the repo with the recorded sha256; regulatory values quote the registry.
registry-ids      Every registry id the engine cites exists in regs/registry.yaml.
no-adverse-tools  AGENTS.md rule 6. No function can lower a benefit, create a debt or close a
                  case, and no API route except /api/calc accepts a write.
"""

from __future__ import annotations

import ast
import dataclasses
import hashlib
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import yaml
from recount_engine.params import Regulatory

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
ALLOWED_WRITES = frozenset({("POST", "/api/calc")})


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


def _cents_name(name: str) -> bool:
    name = name.lower()
    return name.endswith("_cents") or name == "cents"


_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef)
# A comprehension's targets are its own (Python 3); only a `:=` inside one binds outside it.
_COMPREHENSIONS = (ast.GeneratorExp, ast.ListComp, ast.SetComp, ast.DictComp)
_NESTED = _SCOPES + _COMPREHENSIONS
_ASSIGNS = (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.NamedExpr)
WHOLE = -1  # a function's whole return value holds cents, not one tuple element of it
# Calls whose result holds cents when an argument does: arithmetic, and the builtins that pass
# a collection's elements through (`for i, amount in enumerate(amounts_cents)`).
CARRY_CALLS = frozenset(
    {"int", "sum", "abs", "min", "max", "divmod", "pow"}
    | {"enumerate", "zip", "sorted", "reversed", "list", "tuple", "set", "frozenset", "iter"}
    | {"next", "filter", "map", "dict"}
)
# Methods whose result holds cents when the object they are called on does.
CARRY_METHODS = frozenset({"values", "items", "get", "pop", "copy", "setdefault"})


def _called(call: ast.Call) -> str:
    func = call.func
    return func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")


def _unstarred(node: ast.AST | None) -> list[ast.expr] | None:
    """The elements of a tuple or list display with no `*`, else None."""
    if isinstance(node, ast.Tuple | ast.List) and not any(
        isinstance(e, ast.Starred) for e in node.elts
    ):
        return node.elts
    return None


@dataclasses.dataclass
class _Money:
    """What one scope holds money in.

    `names` are the scope's names given cents, `attributes` the attribute names given cents
    anywhere in the module (`self.balance = amount_cents`), and `functions` maps each function
    that returns cents to the tuple positions that hold them (WHOLE for the whole value).
    """

    names: set[str]
    attributes: set[str]
    functions: dict[str, set[int]]

    def __call__(self, node: ast.AST, numbers: bool = True) -> bool:
        """A number (when `numbers`), or any expression built from a value that holds cents."""

        def money(child: ast.AST) -> bool:
            return self(child, numbers)

        if isinstance(node, ast.Constant):
            value = node.value
            return numbers and isinstance(value, int | float) and not isinstance(value, bool)
        if isinstance(node, ast.Name):
            return _cents_name(node.id) or node.id in self.names
        if isinstance(node, ast.Attribute):
            return _cents_name(node.attr) or node.attr in self.attributes
        if isinstance(node, ast.Subscript):
            key = node.slice
            if isinstance(key, ast.Constant) and isinstance(key.value, str):
                return _cents_name(key.value)
            if isinstance(key, ast.Constant) and type(key.value) is int:
                return self.part(node.value, key.value, numbers)
            return money(node.value)
        if isinstance(node, ast.UnaryOp):
            return money(node.operand)
        if isinstance(node, ast.BinOp):
            return money(node.left) or money(node.right)
        if isinstance(node, ast.IfExp):
            return money(node.body) or money(node.orelse)
        if isinstance(node, ast.Tuple | ast.List | ast.Set):
            return any(money(e) for e in node.elts)
        if isinstance(node, ast.GeneratorExp | ast.ListComp | ast.SetComp):
            return self._within(node)(node.elt, numbers)
        if isinstance(node, ast.Dict):  # a `**mapping` entry has no key
            return any(money(k) for k in node.keys if k is not None) or any(
                money(v) for v in node.values
            )
        if isinstance(node, ast.DictComp):
            inner = self._within(node)
            return inner(node.key, numbers) or inner(node.value, numbers)
        if isinstance(node, ast.NamedExpr | ast.Await):
            return money(node.value)
        if isinstance(node, ast.Call):
            called = _called(node)
            if _cents_name(called) or called in self.functions:
                return True
            if isinstance(node.func, ast.Attribute) and called in CARRY_METHODS:
                return money(node.func.value)
            return called in CARRY_CALLS and any(money(a) for a in node.args)
        return False

    def _within(self, node: ast.GeneratorExp | ast.ListComp | ast.SetComp | ast.DictComp) -> _Money:
        """The money inside a comprehension: this scope's, plus its own targets."""
        inner = _Money(set(self.names), self.attributes, self.functions)
        for generator in node.generators:
            source = generator.iter
            inner.bind(generator.target, _element(source), inner.holds_cents(source))
        return inner

    def holds_cents(self, node: ast.AST) -> bool:
        """Built from a value that holds cents; a number alone does not make a name money."""
        return self(node, numbers=False)

    def part(self, value: ast.AST, position: int, numbers: bool = False) -> bool:
        """Whether element `position` of `value` is money, as far as can be told."""
        elements = _unstarred(value)
        if elements is not None and -len(elements) <= position < len(elements):
            return self(elements[position], numbers)
        if isinstance(value, ast.Call) and _called(value) in self.functions:
            positions = self.functions[_called(value)]
            return WHOLE in positions or position in positions
        return self(value, numbers)

    def returned(self, value: ast.AST) -> set[int]:
        """The positions of a returned value that hold cents."""
        elements = _unstarred(value)
        if elements is not None:
            return {i for i, element in enumerate(elements) if self.holds_cents(element)}
        if isinstance(value, ast.Call) and _called(value) in self.functions:
            return set(self.functions[_called(value)])
        return {WHOLE} if self.holds_cents(value) else set()

    def bind(self, target: ast.AST, value: ast.AST | None, holds: bool) -> None:
        """Mark what `target` names as money where the value it receives holds cents.

        With the assigned `value` known, a tuple target is matched element by element, so
        `months, owed = totals(units)` marks only `owed`. A subscript or `*` target marks its
        container: `rows[i] = a_cents` marks `rows`, not `i`.
        """
        targets = _unstarred(target)
        if targets is not None:
            values = _unstarred(value)
            for i, element in enumerate(targets):
                if values is not None and len(values) == len(targets):
                    self.bind(element, values[i], self.holds_cents(values[i]))
                else:
                    self.bind(element, None, self.part(value, i) if value is not None else holds)
            return
        if not holds:
            return
        while isinstance(target, ast.Subscript | ast.Starred):
            target = target.value
        if isinstance(target, ast.Name):
            self.names.add(target.id)
        elif isinstance(target, ast.Attribute):
            self.attributes.add(target.attr)
        elif isinstance(target, ast.Tuple | ast.List):  # a starred unpacking: every name
            for element in target.elts:
                self.bind(element, None, holds)


def _own(scope: ast.AST) -> Iterator[ast.AST]:
    """The nodes of a scope, without those of the functions and comprehensions inside it."""
    stack = list(ast.iter_child_nodes(scope))
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, _NESTED):
            stack.extend(ast.iter_child_nodes(node))


def _bindings(node: ast.AST) -> Iterator[tuple[ast.AST, ast.AST | None, ast.AST]]:
    """(target, assigned value or None, the expression its value comes from) per binding.

    Assignments give their value; `for`, comprehensions and `with ... as` give a value drawn
    from an expression (an element of the iterable, the context manager), so a target bound
    from a collection of cents is money.
    """
    if isinstance(node, _ASSIGNS) and node.value is not None:
        for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
            yield target, node.value, node.value
    elif isinstance(node, ast.For | ast.AsyncFor | ast.comprehension):
        yield node.target, _element(node.iter), node.iter
    elif isinstance(node, ast.withitem) and node.optional_vars is not None:
        yield node.optional_vars, None, node.context_expr


def _element(iterable: ast.AST) -> ast.AST | None:
    """A stand-in for one element of `iterable`, where its tuple shape is known.

    `enumerate(x)` gives (a count, an element of x), `zip(a, b)` gives (an element of a, one
    of b) and `x.items()` gives (a key, a value of x), so only the parts drawn from cents are
    money. A collection stands in for its own elements.
    """
    if not isinstance(iterable, ast.Call) or any(isinstance(a, ast.Starred) for a in iterable.args):
        return None
    called, args = _called(iterable), iterable.args
    if isinstance(iterable.func, ast.Name) and called == "enumerate" and args:
        return ast.Tuple([ast.Constant(None), args[0]], ast.Load())
    if isinstance(iterable.func, ast.Name) and called == "zip" and args:
        return ast.Tuple(list(args), ast.Load())
    if isinstance(iterable.func, ast.Attribute) and called == "items" and not args:
        return ast.Tuple([ast.Constant(None), iterable.func.value], ast.Load())
    return None


def _money_by_scope(tree: ast.Module) -> tuple[dict[int, _Money], _Money]:
    """The money in force at each true division, and the module's own.

    Followed until nothing new is found: a name is money in its function or comprehension
    (and the scopes nested in it) once a binding there gives it a value that holds cents; an
    attribute is money once any assignment in the module gives it cents; a function is money
    once one of its own returns is.
    """
    scopes: list[tuple[ast.AST, int | None]] = [(tree, None)]
    index = 0
    while index < len(scopes):
        scopes.extend((n, index) for n in _own(scopes[index][0]) if isinstance(n, _NESTED))
        index += 1
    # Where a `:=` binds: the nearest enclosing function or the module, never a comprehension.
    home = list(range(len(scopes)))
    for index, (scope, parent) in enumerate(scopes):
        if isinstance(scope, _COMPREHENSIONS) and parent is not None:
            home[index] = home[parent]
    functions: dict[str, set[int]] = {}
    attributes: set[str] = set()
    names: list[set[str]] = [set() for _ in scopes]

    def size() -> int:
        return sum(map(len, functions.values())) + len(attributes) + sum(map(len, names))

    while True:
        before = size()
        for index, (scope, parent) in enumerate(scopes):
            if parent is not None:
                names[index] |= names[parent]
            money = _Money(names[index], attributes, functions)
            for node in _own(scope):
                if isinstance(node, ast.Return) and isinstance(scope, _SCOPES):
                    positions = money.returned(node.value) if node.value is not None else set()
                    if positions:
                        functions.setdefault(scope.name, set()).update(positions)
                binder = money
                if isinstance(node, ast.NamedExpr) and home[index] != index:
                    binder = _Money(names[home[index]], attributes, functions)
                for target, value, source in _bindings(node):
                    binder.bind(target, value, money.holds_cents(source))
        if size() == before:
            break
    at: dict[int, _Money] = {}
    for index, (scope, _) in enumerate(scopes):
        money = _Money(names[index], attributes, functions)
        for node in _own(scope):
            if isinstance(node, ast.BinOp | ast.AugAssign) and isinstance(node.op, ast.Div):
                at[id(node)] = money
    return at, _Money(names[0], attributes, functions)


PATH_WORDS = frozenset({"dir", "path", "root", "folder", "file"})


def _path_name(name: str) -> bool:
    """A name with a whole path word in it: params_dir, ROOT, FilePath; not profile_total."""
    return any(word.removesuffix("s") in PATH_WORDS for word in _snake(name).split("_"))


def _is_path(node: ast.AST) -> bool:
    """The left side of a `/` that joins paths: Path(...), a *_dir/*_path name, .parent, ..."""
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Name):
            return func.id in {"Path", "PurePath", "PurePosixPath"}
        return isinstance(func, ast.Attribute) and _is_path(func.value)
    if isinstance(node, ast.Name):
        return _path_name(node.id)
    if isinstance(node, ast.Attribute):
        return node.attr in {"parent", "parents"} or _path_name(node.attr)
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
        money_at, module_money = _money_by_scope(tree)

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
                # No `/` may touch money; in the engine every `/` must also be a path join.
                # A division the scope walk did not reach (a default argument, a decorator)
                # is judged by the module's money.
                is_money = money_at.get(id(node), module_money)
                bad = any(is_money(o) for o in operands)
                if in_engine and not _is_path(operands[0]):
                    bad = True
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
    except (OSError, ValueError):  # ValueError: an embedded NUL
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
            elif not isinstance(source_id, str):
                add(rel, f"{where} cites {source_id!r}, which is not a source id")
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
    expected = {field.name for field in dataclasses.fields(Regulatory)}
    for key in sorted(expected - values.keys()):
        add(rel, f"{key}: missing (the engine needs it)")
    for key in sorted(values.keys() - expected):
        add(rel, f"{key}: is not a value the engine knows")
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
        number = value.get("value")
        if isinstance(number, float):
            add(rel, f"{key}: {number!r} is a float")
        elif not isinstance(number, int) or isinstance(number, bool) or number < 0:
            add(rel, f"{key}: {number!r} is not a whole number of cents or percent")
    return violations
