"""T-006 invariants: each fails on a violation and passes on a clean tree, and the repo passes."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from tools.verify.invariants import (
    check_no_adverse_tools,
    check_no_float_money,
    check_params_sources,
    check_registry_ids,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _tree(tmp_path: Path, files: dict[str, str | bytes]) -> Path:
    for rel, content in files.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
    return tmp_path


# ---- no-float-money -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("where", "code", "what"),
    [
        ("engine/recount_engine/x.py", "RATE = 0.3\n", "float literal"),
        (
            "engine/recount_engine/x.py",
            "def f(a: int) -> int:\n    return int(float(a))\n",
            "float(",
        ),
        ("engine/recount_engine/x.py", "def f(a: int) -> int:\n    return round(a)\n", "round("),
        ("engine/recount_engine/x.py", "import math\n", "math"),
        ("engine/recount_engine/x.py", "from decimal import Decimal\n", "decimal"),
        ("engine/recount_engine/x.py", "def f(a: int) -> int:\n    return a / 2\n", "division"),
        (
            "lookback/x.py",
            "def f(total_cents: int) -> int:\n    return total_cents / 3\n",
            "division",
        ),
        ("api/x.py", "fee_cents = 1e2\n", "float literal"),
        (
            "lookback/x.py",
            "def f(h: H) -> float:\n    return (h.a_cents + h.b_cents) / h.n\n",
            "division",
        ),
        (
            "api/x.py",
            "def f(r: dict[str, int]) -> float:\n    return r['remedy_cents'] / 2\n",
            "division",
        ),
        (
            "engine/recount_engine/x.py",
            "def f(total: int, n: int) -> float:\n    return total / n\n",
            "division",
        ),
        (
            "engine/recount_engine/x.py",
            "def f(root_cents: int, household_size: int) -> float:\n"
            "    return root_cents / household_size\n",
            "division",
        ),
        (
            "engine/recount_engine/x.py",
            "def f(profile_total: int, n: int) -> float:\n    return profile_total / n\n",
            "division",
        ),
        (
            "api/x.py",
            "def f(units: list[dict[str, int]], count: int) -> float:\n"
            "    return sum(u['remedy_cents'] for u in units) / count\n",
            "division",
        ),
        (
            "api/x.py",
            "def totals(units: list[dict[str, int]]) -> tuple[int, int]:\n"
            "    return len(units), sum(u['remedy_cents'] for u in units)\n"
            "def mean(units: list[dict[str, int]], n: int) -> float:\n"
            "    return totals(units)[1] / n\n",
            "division",
        ),
        (
            "lookback/x.py",
            "def totals(units: list[dict[str, int]]) -> tuple[int, int]:\n"
            "    return len(units), sum(u['remedy_cents'] for u in units)\n"
            "def mean(units: list[dict[str, int]], n: int) -> float:\n"
            "    months, owed = totals(units)\n"
            "    return owed / n\n",
            "division",
        ),
        (
            "lookback/x.py",
            "def f(amounts_cents: list[int], n: int) -> float:\n"
            "    return sum(c / n for c in amounts_cents)\n",
            "division",
        ),
        (
            "api/x.py",
            "def f(amounts_cents: list[int], n: int) -> list[float]:\n"
            "    return [c / n for c in amounts_cents]\n",
            "division",
        ),
        (
            "lookback/x.py",
            "def f(amounts_cents: list[int], n: int) -> None:\n"
            "    for c in amounts_cents:\n"
            "        print(c / n)\n",
            "division",
        ),
        (
            "lookback/x.py",
            "def f(account_cents: Account, n: int) -> float:\n"
            "    with account_cents as c:\n"
            "        return c / n\n",
            "division",
        ),
        (
            "lookback/x.py",
            "class Ledger:\n"
            "    def __init__(self, amount_cents: int) -> None:\n"
            "        self.balance = amount_cents\n"
            "    def share(self, n: int) -> float:\n"
            "        return self.balance / n\n",
            "division",
        ),
        (
            "lookback/x.py",
            "def f(amounts_cents: list[int], n: int) -> None:\n"
            "    for index, amount in enumerate(amounts_cents):\n"
            "        print(index // n, amount / n)\n",
            "division",
        ),
        (
            "api/x.py",
            "def f(amounts_cents: list[int], names: list[str], n: int) -> None:\n"
            "    for name, amount in zip(names, sorted(amounts_cents)):\n"
            "        print(name, amount / n)\n",
            "division",
        ),
        (
            "api/x.py",
            "def f(by_unit_cents: dict[str, int], n: int) -> None:\n"
            "    for unit, owed in by_unit_cents.items():\n"
            "        print(unit, owed / n)\n",
            "division",
        ),
        ("lookback/x.py", "def f(n: int) -> float:\n    return [100][0] / n\n", "division"),
        (
            "lookback/x.py",
            "def f(base_cents: int, n: int) -> None:\n"
            "    prices = {'a': base_cents}\n"
            "    for key, value in prices.items():\n"
            "        print(key, value / n)\n",
            "division",
        ),
        (
            "api/x.py",
            "def f(amounts_cents: list[int], n: int) -> list[float]:\n"
            "    return [a / n for a in map(abs, amounts_cents)]\n",
            "division",
        ),
        (
            "lookback/x.py",
            "def f(amounts_cents: list[int], n: int) -> float:\n"
            "    by_key = {amount: 'x' for amount in amounts_cents}\n"
            "    return next(iter(by_key)) / n\n",
            "division",
        ),
        (
            "api/x.py",
            "def f(base_cents: int, n: int) -> float:\n"
            "    by_key = {base_cents: 'x'}\n"
            "    return next(iter(by_key)) / n\n",
            "division",
        ),
        (
            "lookback/x.py",
            "def f(amounts_cents: list[int], n: int) -> float:\n"
            "    [(last := c) for c in amounts_cents]\n"
            "    return last / n\n",
            "division",
        ),
    ],
)
def test_float_money_is_reported(tmp_path: Path, where: str, code: str, what: str) -> None:
    root = _tree(tmp_path, {where: code})
    found = check_no_float_money(root)
    assert len(found) == 1 and what in found[0].message and found[0].path == where


def test_integer_money_and_path_joins_pass(tmp_path: Path) -> None:
    code = (
        "from pathlib import Path\n"
        "ROOT = Path('x')\n"
        "def f(a_cents: int, folder: Path) -> tuple[int, Path]:\n"
        "    return a_cents * 30 // 100, ROOT / 'params' / folder.name\n"
    )
    root = _tree(tmp_path, {"engine/recount_engine/x.py": code, "lookback/y.py": code})
    assert check_no_float_money(root) == []


@pytest.mark.parametrize(
    "code",
    [
        # Arithmetic with a number does not make a name money.
        "def f(rows: list[int], batches: int) -> float:\n"
        "    count = len(rows) + 1\n"
        "    return count / batches\n",
        # Money in one function does not make the same name money in another.
        "def g(a_cents: int) -> int:\n"
        "    value = a_cents * 2\n"
        "    return value // 3\n"
        "def h(value: int, n: int) -> float:\n"
        "    return value / n\n",
        # A nested helper that returns cents does not make the outer function money.
        "def outer(units: list[dict[str, int]]) -> int:\n"
        "    def inner() -> int:\n"
        "        return sum(u['remedy_cents'] for u in units)\n"
        "    return len(units)\n"
        "def share(units: list[dict[str, int]], n: int) -> float:\n"
        "    return outer(units) / n\n",
        # Only the element of a returned tuple that holds cents is money.
        "def totals(units: list[dict[str, int]]) -> tuple[int, int]:\n"
        "    return len(units), sum(u['remedy_cents'] for u in units)\n"
        "def per_batch(units: list[dict[str, int]], n: int) -> float:\n"
        "    months, owed = totals(units)\n"
        "    return months / n + totals(units)[0] / n + owed // n\n",
        # The count from enumerate and the key from items() are not money.
        "def f(amounts_cents: list[int], by_cents: dict[str, int], n: int) -> float:\n"
        "    for index, amount in enumerate(amounts_cents):\n"
        "        print(index / n, amount // n)\n"
        "    return sum(len(key) / n for key, _ in by_cents.items())\n",
        # A comprehension's target is its own; it does not change the function's name.
        "def f(amounts_cents: list[int], n: int) -> float:\n"
        "    count = 12\n"
        "    print([count for count in amounts_cents])\n"
        "    return count / n\n",
        # Assigning cents to an element marks the container, not the index.
        "def f(rows: list[int], a_cents: int, i: int, n: int) -> float:\n"
        "    rows[i] = a_cents\n"
        "    return i / n\n",
    ],
)
def test_division_of_values_that_hold_no_cents_passes(tmp_path: Path, code: str) -> None:
    root = _tree(tmp_path, {"lookback/x.py": code})
    assert check_no_float_money(root) == []


def test_money_in_a_default_argument_is_reported(tmp_path: Path) -> None:
    code = "def f(total_cents: int, share: float = TOTAL_CENTS / N) -> None: ...\n"
    root = _tree(tmp_path, {"api/x.py": code})
    assert len(check_no_float_money(root)) == 1


def test_there_is_no_exemption_marker(tmp_path: Path) -> None:
    root = _tree(tmp_path, {"lookback/x.py": "P = 0.6  # not money: a probability\n"})
    assert len(check_no_float_money(root)) == 1


def test_a_file_that_does_not_parse_is_reported(tmp_path: Path) -> None:
    root = _tree(tmp_path, {"api/x.py": "def (:\n"})
    found = check_no_float_money(root)
    assert len(found) == 1 and "cannot be parsed" in found[0].message


# ---- registry-ids ---------------------------------------------------------------------------

REGISTRY = "entries:\n- id: REG-273.9-a\n  text: x\n- id: REG-273.10-e-1-ii-A\n  text: y\n"


def test_unknown_registry_ids_in_the_engine_are_reported(tmp_path: Path) -> None:
    code = 'RULES = ["REG-273.9-a", "REG-273.9-z"]\n'
    root = _tree(tmp_path, {"regs/registry.yaml": REGISTRY, "engine/recount_engine/r.py": code})
    found = check_registry_ids(root)
    assert [v.message for v in found] == ["REG-273.9-z is not in regs/registry.yaml"]


def test_a_registry_id_with_extra_characters_is_reported(tmp_path: Path) -> None:
    code = 'RULES = ["REG-273.9-a-"]\n'
    root = _tree(tmp_path, {"regs/registry.yaml": REGISTRY, "engine/recount_engine/r.py": code})
    assert [v.message for v in check_registry_ids(root)] == [
        "REG-273.9-a- is not in regs/registry.yaml"
    ]


def test_known_registry_ids_pass(tmp_path: Path) -> None:
    code = 'RULES = ["REG-273.9-a", "REG-273.10-e-1-ii-A"]\n'
    root = _tree(tmp_path, {"regs/registry.yaml": REGISTRY, "engine/recount_engine/r.py": code})
    assert check_registry_ids(root) == []


# ---- no-adverse-tools -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "code",
    [
        "def reduce_benefit(x: int) -> int:\n    return x\n",
        "def close_case() -> None:\n    pass\n",
        "async def create_debt() -> None:\n    pass\n",
        "class RecoupAllotment:\n    pass\n",
        "def terminate_household() -> None:\n    pass\n",
        "def benefit_reduction() -> None:\n    pass\n",
        "class CaseClosure:\n    pass\n",
        "def household_termination() -> None:\n    pass\n",
        "def claim_denial() -> None:\n    pass\n",
    ],
)
def test_adverse_functions_are_reported(tmp_path: Path, code: str) -> None:
    root = _tree(tmp_path, {"lookback/x.py": code})
    found = check_no_adverse_tools(root)
    assert len(found) == 1 and found[0].path == "lookback/x.py"


def test_write_routes_other_than_calc_are_reported(tmp_path: Path) -> None:
    code = (
        "from fastapi import APIRouter\nrouter = APIRouter()\n"
        '@router.post("/api/calc")\ndef calc() -> None: ...\n'
        '@router.delete("/api/lookbacks/{appeal}")\ndef forget() -> None: ...\n'
    )
    root = _tree(tmp_path, {"api/routes/x.py": code})
    found = check_no_adverse_tools(root)
    assert [v.message for v in found] == ["write route DELETE /api/lookbacks/{appeal}"]


@pytest.mark.parametrize(
    ("code", "message"),
    [
        ('@router.api_route("/api/x", methods=["GET", "POST"])\ndef f() -> None: ...\n',
         "write route POST /api/x"),
        ('router.add_api_route("/api/y", f, methods=["PUT"])\n', "write route PUT /api/y"),
        ('router.add_api_route("/api/z", f, methods=METHODS)\n', "write route UNKNOWN /api/z"),
        ('app.add_route("/api/w", f, methods=("DELETE",))\n', "write route DELETE /api/w"),
    ],
)  # fmt: skip
def test_other_write_route_forms_are_reported(tmp_path: Path, code: str, message: str) -> None:
    root = _tree(tmp_path, {"api/routes/x.py": code})
    assert [v.message for v in check_no_adverse_tools(root)] == [message]


def test_get_routes_in_any_form_pass(tmp_path: Path) -> None:
    code = (
        '@router.get("/api/a")\ndef a() -> None: ...\n'
        '@router.api_route("/api/b")\ndef b() -> None: ...\n'
        'router.add_api_route("/api/c", b, methods=["GET", "HEAD"])\n'
    )
    root = _tree(tmp_path, {"api/routes/x.py": code})
    assert check_no_adverse_tools(root) == []


def test_ordinary_names_pass(tmp_path: Path) -> None:
    code = (
        "def propose_remedy() -> None: ...\n"
        "def closed() -> None: ...\n"  # an appeal state name, not an action
        "def reduce_lines(lines: list[int]) -> int:\n    return sum(lines)\n"
    )
    root = _tree(tmp_path, {"lookback/x.py": code})
    assert check_no_adverse_tools(root) == []


# ---- params-sources -------------------------------------------------------------------------


def _params_tree(tmp_path: Path) -> tuple[Path, dict[str, object]]:
    """A copy of the real parameter files and their source documents."""
    for rel in ("engine/params", "regs/registry.yaml"):
        src = REPO_ROOT / rel
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dst)
        else:
            shutil.copy(src, dst)
    data: dict[str, object] = json.loads((tmp_path / "engine/params/fy2027.json").read_text())
    sources = data["sources"]
    assert isinstance(sources, dict)
    for source in sources.values():
        rel = source["file"]
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO_ROOT / rel, tmp_path / rel)
    fy2024 = json.loads((tmp_path / "engine/params/fy2024.json").read_text())
    for source in fy2024["sources"].values():
        rel = source["file"]
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO_ROOT / rel, tmp_path / rel)
    return tmp_path, data


@pytest.mark.skipif(
    not (REPO_ROOT / "data/sources/usda/fna.snap-cola2027.pdf").exists(),
    reason="source documents not in this checkout",
)
class TestParamsSources:
    def test_the_real_files_pass(self, tmp_path: Path) -> None:
        root, _ = _params_tree(tmp_path)
        assert check_params_sources(root) == []

    def test_a_section_without_a_source_is_reported(self, tmp_path: Path) -> None:
        root, data = _params_tree(tmp_path)
        section = data["max_allotment"]
        assert isinstance(section, dict)
        del section["contiguous"]["source"]
        (root / "engine/params/fy2027.json").write_text(json.dumps(data), "utf-8")
        found = check_params_sources(root)
        assert any("max_allotment.contiguous" in v.message for v in found)

    def test_an_unknown_source_id_is_reported(self, tmp_path: Path) -> None:
        root, data = _params_tree(tmp_path)
        section = data["minimum_benefit"]
        assert isinstance(section, dict)
        section["source"]["source_id"] = "SOMEWHERE-ELSE"
        (root / "engine/params/fy2027.json").write_text(json.dumps(data), "utf-8")
        found = check_params_sources(root)
        assert any("SOMEWHERE-ELSE" in v.message for v in found)

    def test_a_changed_source_document_is_reported(self, tmp_path: Path) -> None:
        root, data = _params_tree(tmp_path)
        sources = data["sources"]
        assert isinstance(sources, dict)
        rel = next(iter(sources.values()))["file"]
        (root / rel).write_bytes(b"not the memo")
        found = check_params_sources(root)
        assert any("sha256" in v.message for v in found)

    @pytest.mark.parametrize("where", ["/etc/hostname", "../outside.pdf", "data/link.pdf"])
    def test_a_source_outside_the_repo_is_reported(self, tmp_path: Path, where: str) -> None:
        root, data = _params_tree(tmp_path / "repo")
        outside = tmp_path / "outside.pdf"
        outside.write_bytes(b"x")
        (root / "data").mkdir(exist_ok=True)
        (root / "data" / "link.pdf").symlink_to(outside)
        sources = data["sources"]
        assert isinstance(sources, dict)
        source = next(iter(sources.values()))
        source["file"] = where
        source["sha256"] = hashlib.sha256(b"x").hexdigest()
        (root / "engine/params/fy2027.json").write_text(json.dumps(data), "utf-8")
        assert any("is not a file in the repo" in v.message for v in check_params_sources(root))

    def test_malformed_records_are_reported_not_raised(self, tmp_path: Path) -> None:
        root, data = _params_tree(tmp_path)
        sources = data["sources"]
        assert isinstance(sources, dict)
        sources[next(iter(sources))] = None
        (root / "engine/params/fy2027.json").write_text(json.dumps(data), "utf-8")
        path = root / "engine/params/regulatory.json"
        reg = json.loads(path.read_text())
        reg["values"]["earned_income_deduction_percent"] = None
        path.write_text(json.dumps(reg), "utf-8")
        messages = [v.message for v in check_params_sources(root)]
        assert any("is not a record" in m for m in messages)
        assert any("earned_income_deduction_percent: is not a record" in m for m in messages)

    def test_a_quote_with_changed_spacing_is_reported(self, tmp_path: Path) -> None:
        root, _ = _params_tree(tmp_path)
        path = root / "engine/params/regulatory.json"
        reg = json.loads(path.read_text())
        quote = reg["values"]["earned_income_deduction_percent"]["quote"]
        reg["values"]["earned_income_deduction_percent"]["quote"] = quote.replace(" ", "  ", 1)
        path.write_text(json.dumps(reg), "utf-8")
        assert any("not verbatim" in v.message for v in check_params_sources(root))

    def test_a_float_value_is_reported(self, tmp_path: Path) -> None:
        root, data = _params_tree(tmp_path)
        section = data["minimum_benefit"]
        assert isinstance(section, dict)
        section["areas"]["contiguous"] = 2500.0
        (root / "engine/params/fy2027.json").write_text(json.dumps(data), "utf-8")
        assert any("float" in v.message for v in check_params_sources(root))

    @pytest.mark.parametrize("source_id", [[], {}, 7])
    def test_a_source_id_that_is_not_a_string_is_reported_not_raised(
        self, tmp_path: Path, source_id: object
    ) -> None:
        root, data = _params_tree(tmp_path)
        section = data["minimum_benefit"]
        assert isinstance(section, dict)
        section["source"]["source_id"] = source_id
        (root / "engine/params/fy2027.json").write_text(json.dumps(data), "utf-8")
        found = check_params_sources(root)
        assert any("minimum_benefit" in v.message for v in found)

    def test_a_source_path_with_a_nul_is_reported_not_raised(self, tmp_path: Path) -> None:
        root, data = _params_tree(tmp_path)
        sources = data["sources"]
        assert isinstance(sources, dict)
        next(iter(sources.values()))["file"] = "data/sources/x\u0000.pdf"
        (root / "engine/params/fy2027.json").write_text(json.dumps(data), "utf-8")
        assert any("is not a file in the repo" in v.message for v in check_params_sources(root))

    @pytest.mark.parametrize("value", [True, False, "20", None, -20, [20]])
    def test_a_regulatory_value_that_is_not_a_whole_number_is_reported(
        self, tmp_path: Path, value: object
    ) -> None:
        root, _ = _params_tree(tmp_path)
        path = root / "engine/params/regulatory.json"
        reg = json.loads(path.read_text())
        reg["values"]["earned_income_deduction_percent"]["value"] = value
        path.write_text(json.dumps(reg), "utf-8")
        found = check_params_sources(root)
        assert any("earned_income_deduction_percent" in v.message for v in found)

    def test_a_regulatory_record_without_a_value_is_reported(self, tmp_path: Path) -> None:
        root, _ = _params_tree(tmp_path)
        path = root / "engine/params/regulatory.json"
        reg = json.loads(path.read_text())
        del reg["values"]["earned_income_deduction_percent"]["value"]
        path.write_text(json.dumps(reg), "utf-8")
        found = check_params_sources(root)
        assert any("earned_income_deduction_percent" in v.message for v in found)

    def test_a_missing_or_unknown_regulatory_value_is_reported(self, tmp_path: Path) -> None:
        root, _ = _params_tree(tmp_path)
        path = root / "engine/params/regulatory.json"
        reg = json.loads(path.read_text())
        reg["values"]["unknown_percent"] = reg["values"].pop("shelter_income_share_percent")
        path.write_text(json.dumps(reg), "utf-8")
        messages = [v.message for v in check_params_sources(root)]
        assert any("shelter_income_share_percent" in m for m in messages)
        assert any("unknown_percent" in m for m in messages)

    def test_a_regulatory_quote_that_is_not_in_the_registry_is_reported(
        self, tmp_path: Path
    ) -> None:
        root, _ = _params_tree(tmp_path)
        path = root / "engine/params/regulatory.json"
        reg = json.loads(path.read_text())
        reg["values"]["earned_income_deduction_percent"]["quote"] = "Twenty-five percent"
        path.write_text(json.dumps(reg), "utf-8")
        found = check_params_sources(root)
        assert any("earned_income_deduction_percent" in v.message for v in found)


# ---- the repository ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "check",
    [check_no_float_money, check_registry_ids, check_no_adverse_tools, check_params_sources],
)
def test_the_repository_passes(check: object) -> None:
    assert callable(check)
    assert check(REPO_ROOT) == []
