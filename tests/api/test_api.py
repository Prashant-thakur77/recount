"""Contract tests for the HTTP API."""

from __future__ import annotations

import importlib
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from recount_engine import Household, Options, calculate
from recount_engine.params import PARAMS_DIR, load

from api.fixtures import golden_cases
from api.main import app
from api.routes import health

client = TestClient(app)


def test_health_reports_loaded_data() -> None:
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert 2027 in body["fiscal_years"]
    assert body["registry_entries"] >= 50
    assert body["engine_version"]


def test_health_lists_only_fiscal_years_the_engine_can_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A parameter file that is malformed or declares another year is not a usable fiscal year."""
    good = json.loads((PARAMS_DIR / "fy2027.json").read_text(encoding="utf-8"))
    (tmp_path / "fy2027.json").write_text(json.dumps(good), encoding="utf-8")
    (tmp_path / "fy2030.json").write_text(json.dumps(good), encoding="utf-8")  # declares 2027
    (tmp_path / "fy2031.json").write_text("{", encoding="utf-8")  # not JSON
    missing_table = {key: value for key, value in good.items() if key != "max_allotment"}
    missing_table["fiscal_year"] = 2032
    (tmp_path / "fy2032.json").write_text(json.dumps(missing_table), encoding="utf-8")
    monkeypatch.setattr(health, "PARAMS_DIR", tmp_path)
    # recount_engine exports the calculate function under the module's name, so import it by path.
    calculate_module = importlib.import_module("recount_engine.calculate")
    monkeypatch.setattr(calculate_module, "load", lambda year: load(year, tmp_path))

    body = client.get("/api/health").json()
    assert body["fiscal_years"] == [2027]
    assert body["unusable_fiscal_years"] == [2030, 2031, 2032]
    assert body["status"] == "degraded"


def _value_paths(params: dict[str, Any]) -> list[tuple[str, ...]]:
    """Every per-area or per-household-type value the engine can read from a parameter file."""
    paths: list[tuple[str, ...]] = []
    for kind in ("gross_130_percent", "net_100_percent"):
        areas = params["income_limits"][kind]["areas"]
        paths += [("income_limits", kind, "areas", area) for area in areas]
    paths += [("max_allotment", area) for area in params["max_allotment"]]
    for table in (
        "minimum_benefit",
        "standard_deduction",
        "excess_shelter_cap",
        "homeless_shelter_deduction",
    ):
        paths += [(table, "areas", area) for area in params[table]["areas"]]
    paths += [("asset_limits", key) for key in ("general", "elderly_or_disabled_member")]
    return paths


def test_health_finds_a_missing_value_in_any_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each value the engine reads, removed in turn, makes its fiscal year unusable."""
    good = json.loads((PARAMS_DIR / "fy2027.json").read_text(encoding="utf-8"))
    (tmp_path / "fy2027.json").write_text(json.dumps(good), encoding="utf-8")
    broken: dict[int, tuple[str, ...]] = {}
    for year, path in enumerate(_value_paths(good), start=2040):
        data = json.loads(json.dumps(good))
        data["fiscal_year"] = year
        node = data
        for key in path[:-1]:
            node = node[key]
        del node[path[-1]]
        (tmp_path / f"fy{year}.json").write_text(json.dumps(data), encoding="utf-8")
        broken[year] = path
    monkeypatch.setattr(health, "PARAMS_DIR", tmp_path)
    calculate_module = importlib.import_module("recount_engine.calculate")
    monkeypatch.setattr(calculate_module, "load", lambda year: load(year, tmp_path))

    body = client.get("/api/health").json()
    assert body["fiscal_years"] == [2027]
    missed = {year: broken[year] for year in broken if year not in body["unusable_fiscal_years"]}
    assert missed == {}


def test_demo_fixture_returns_exact_cents() -> None:
    response = client.get("/api/demo/allotment", params={"fixture": "cbpp-3person-fy2027"})
    assert response.status_code == 200
    body = response.json()
    assert body["allotment_cents"] == 67300
    assert body["fiscal_year"] == 2027
    assert any(line["id"] == "SNAP.NET_30PCT" for line in body["lines"])
    assert all(line["excerpt"] for line in body["lines"])


def test_unknown_fixture_is_404() -> None:
    assert client.get("/api/demo/allotment", params={"fixture": "nope"}).status_code == 404


def test_demo_fixture_requires_a_name() -> None:
    assert client.get("/api/demo/allotment").status_code == 422


def test_fixtures_list_uses_public_names() -> None:
    ids = [f["id"] for f in client.get("/api/demo/fixtures").json()]
    assert "cbpp-3person-fy2027" in ids and len(ids) == len(golden_cases())


@pytest.mark.parametrize("case_id", sorted(golden_cases()))
def test_api_equals_engine_for_every_golden_household(case_id: str) -> None:
    case: dict[str, Any] = golden_cases()[case_id]
    payload = {"household": case["household"], "options": case.get("options", {})}
    body = client.post("/api/calc", json=payload).json()
    expected = calculate(Household(**case["household"]), Options(**case.get("options", {})))
    assert body == expected.model_dump(mode="json")
    assert body["allotment_cents"] == case["expected"]["allotment_cents"]


@pytest.mark.parametrize(
    "payload",
    [
        {"household": {"fiscal_year": 2027}},  # no unit size
        {"household": {"fiscal_year": 2027, "unit_size": 0}},
        {"household": {"fiscal_year": 2027, "unit_size": 2, "earned_income_cents": -1}},
        {"household": {"fiscal_year": 2027, "unit_size": 2, "earned_income_cents": 12.5}},
        {"household": {"fiscal_year": 2027, "unit_size": 1, "elderly_or_disabled_members": 2}},
        {"household": {"fiscal_year": 2027, "unit_size": 2, "surprise": 1}},
        {"household": {"fiscal_year": 2027, "unit_size": 2}, "options": {"x": 1}},
    ],
)
def test_invalid_input_is_rejected(payload: dict[str, Any]) -> None:
    assert client.post("/api/calc", json=payload).status_code == 422


def test_openapi_documents_every_route() -> None:
    paths = client.get("/openapi.json").json()["paths"]
    assert set(paths) >= {"/api/health", "/api/calc", "/api/demo/allotment", "/api/demo/fixtures"}
    assert "requestBody" in paths["/api/calc"]["post"]


def _routes(routes: list[Any]) -> list[tuple[str, set[str]]]:
    """Every route in the app, including those inside included routers."""
    found: list[tuple[str, set[str]]] = []
    for route in routes:
        inner = getattr(route, "original_router", None) or getattr(route, "router", None)
        if inner is not None and hasattr(inner, "routes"):
            found += _routes(list(inner.routes))
        elif hasattr(route, "path"):
            found.append((route.path, set(getattr(route, "methods", None) or ())))
    return found


def test_no_route_changes_data() -> None:
    """AGENTS.md rule 6: the only non-GET routes are the pure calculation and Ask Recount.

    T-033 added POST /api/ask deliberately: it runs the same calculation, asks an LLM to explain
    it and returns a checked answer. It stores nothing and changes nothing.
    """
    routes = _routes(list(app.routes))
    assert ("/api/calc", {"POST"}) in routes
    writes = {
        (path, method)
        for path, methods in routes
        for method in methods
        if method not in {"GET", "HEAD", "OPTIONS"}
    }
    assert writes == {("/api/calc", "POST"), ("/api/ask", "POST")}


def test_calc_takes_verified_shelter_costs_and_returns_the_unverified_note() -> None:
    """T-013, 7 CFR 273.9(d)(6)(i): golden G19 and G20 through the API."""
    household = {
        "fiscal_year": 2027,
        "unit_size": 1,
        "earned_income_cents": 80000,
        "shelter_costs_cents": 60000,
        "homeless_shelter_deduction": True,
        "assets_cents": 0,
    }
    unverified = client.post("/api/calc", json={"household": household}).json()
    assert unverified["allotment_cents"] == 24000
    assert unverified["if_costs_verified_allotment_cents"] == 29500
    option = next(x for x in unverified["lines"] if x["id"] == "SNAP.HOMELESS_ACTUAL_COSTS_OPTION")
    assert option["excerpt_id"] == "REG-273.9-d-6-i"
    verified = client.post(
        "/api/calc", json={"household": {**household, "shelter_costs_verified": True}}
    ).json()
    assert verified["allotment_cents"] == 29500
    assert verified["if_costs_verified_allotment_cents"] is None
    bad = {**household, "shelter_costs_verified": "yes"}
    assert client.post("/api/calc", json={"household": bad}).status_code == 422


def test_fixtures_carry_shelter_cost_verification_only_when_stated() -> None:
    fixtures = {f["id"]: f for f in client.get("/api/demo/fixtures").json()}
    assert fixtures["G19-homeless-higher-verified-costs"]["household"]["shelter_costs_verified"]
    assert "shelter_costs_verified" not in fixtures["G06-homeless-deduction"]["household"]
