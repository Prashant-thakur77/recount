"""The README's setup guide matches the project files, and its example request works (T-041)."""

from __future__ import annotations

import json
import re
import subprocess
import tomllib
from pathlib import Path

from fastapi.testclient import TestClient

from api.fixtures import fixture
from api.main import app

ROOT = Path(__file__).resolve().parents[2]
README = (ROOT / "README.md").read_text(encoding="utf-8")
MAKEFILE = (ROOT / "Makefile").read_text(encoding="utf-8")
EXAMPLE = ROOT / "docs" / "examples" / "calc-request.json"


def _section(title: str) -> str:
    match = re.search(rf"^## {re.escape(title)}\n(.*?)(?=^## |\Z)", README, re.M | re.S)
    assert match, f"README has no '## {title}' section"
    return match.group(1)


def _minimum(spec: str) -> str:
    match = re.fullmatch(r">=\s*(\d+(?:\.\d+)?)", spec.strip())
    assert match, f"unexpected version range {spec!r}"
    return match.group(1)


def test_the_prerequisites_name_the_minimum_versions_the_project_files_require() -> None:
    python = _minimum(
        tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["requires-python"]
    )
    nodes = {
        _minimum(json.loads((ROOT / folder / "package.json").read_text("utf-8"))["engines"]["node"])
        for folder in ("web", "reference")
    }
    assert len(nodes) == 1, f"web and reference require different Node versions: {nodes}"
    prerequisites = _section("Prerequisites")
    assert f"Python {python}+" in prerequisites
    assert f"Node {nodes.pop()}+" in prerequisites
    for tool in ("uv", "npm", "git"):
        assert re.search(rf"\b{tool}\b", prerequisites), tool


def test_every_npx_command_runs_where_its_package_is_installed() -> None:
    for line in README.splitlines() + MAKEFILE.splitlines():
        for command in re.findall(r"npx [a-z-]+", line):
            package = command.split()[1]
            if package == "playwright":
                assert "cd web" in line or "web/" in line, line  # the copy web/ locks


def test_make_browsers_installs_the_locked_playwright_browser() -> None:
    out = subprocess.run(
        ["make", "-n", "browsers"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    assert "cd web && npx playwright install chromium" in out
    assert "make browsers" in _section("Run it")
    assert "--with-deps" in README


def test_make_serve_takes_a_checked_port() -> None:
    assert re.search(r"^PORT \?= 8000$", MAKEFILE, re.M)
    out = subprocess.run(
        ["make", "-n", "serve", "PORT=8123"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    assert '--port "$PORT"' in out  # read by the shell from the environment, never pasted in
    check = re.search(r"case \"\$PORT\" in .*?esac", out)
    assert check, out
    for port, ok in (("8123", True), ("", False), ("80; rm -rf x", False), ("8o", False)):
        result = subprocess.run(
            ["sh", "-c", check.group(0)], env={"PORT": port, "PATH": "/usr/bin:/bin"}
        )
        assert (result.returncode == 0) is ok, port
    assert "PORT=" in _section("Run it")
    # the port is checked before the UI build, so a typo fails at once
    order = subprocess.run(
        ["make", "-n", "serve"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    assert order.index('case "$PORT"') < order.index("npm run build")
    # even in parallel, an invalid port stops make before anything is built
    bad = subprocess.run(
        ["make", "-j4", "serve", "PORT=abc"], cwd=ROOT, capture_output=True, text=True
    )
    assert bad.returncode != 0 and "PORT must be a number" in bad.stderr
    assert "npm run build" not in bad.stdout + bad.stderr


def test_the_example_request_is_the_committed_demo_household_and_works() -> None:
    body = json.loads(EXAMPLE.read_text("utf-8"))
    case = fixture("cbpp-3person-fy2027")
    assert case is not None
    assert body == {"household": case["household"], "options": case.get("options", {})}
    response = TestClient(app).post("/api/calc", json=body)
    assert response.status_code == 200
    answer = response.json()
    assert answer["allotment_cents"] == case["expected"]["allotment_cents"]
    assert answer["status"] == case["expected"]["status"]
    # the README describes the answer's fields by name
    assert answer["lines"] and all(line["rule"] for line in answer["lines"])
    run_it = _section("Run it")
    assert f"`allotment_cents` {case['expected']['allotment_cents']}" in run_it
    assert "`lines`" in run_it and "`rule`" in run_it
    run_it = _section("Run it")
    assert "-d @docs/examples/calc-request.json" in run_it
    assert "${PORT:-8000}/api/calc" in run_it  # the same port make serve uses
    assert "/api/calc" in run_it


def test_the_guide_says_what_serve_and_the_skipped_tests_need() -> None:
    run_it = _section("Run it")
    assert "--reload" in run_it and "rebuilds the UI" in run_it
    assert "make qc-download" in run_it
