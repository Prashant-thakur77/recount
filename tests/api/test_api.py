"""Contract tests for the HTTP API."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from recount_engine import Household, Options, calculate

from api.fixtures import golden_cases
from api.main import app

client = TestClient(app)


def test_health_reports_loaded_data() -> None:
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert 2027 in body["fiscal_years"]
    assert body["registry_entries"] >= 50
    assert body["engine_version"]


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
    """AGENTS.md rule 6: the only non-GET route is the pure calculation."""
    routes = _routes(list(app.routes))
    assert ("/api/calc", {"POST"}) in routes
    writes = {
        (path, method)
        for path, methods in routes
        for method in methods
        if method not in {"GET", "HEAD", "OPTIONS"}
    }
    assert writes == {("/api/calc", "POST")}
