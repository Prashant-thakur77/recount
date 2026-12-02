"""The smoke test passes only on exact cents, and reports every failed check."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from tools import smoke

GOOD = {
    "allotment_cents": 67300,
    "fiscal_year": 2027,
    "lines": [{"id": "SNAP.NET_30PCT"}],
}


CHECKS_OK = {"remedies_csv_sha256": True, "totals_equal_summary": True}


def _lookback(path: str, checks: dict[str, bool], queue_error: str | None = None) -> bytes | None:
    if path == "/api/lookbacks":
        return json.dumps([{"appeal": "A-001"}]).encode()
    if path == "/api/lookbacks/A-001":
        return json.dumps({"summary": {}, "checks": checks}).encode()
    if path == "/api/lookbacks/A-001/queue":
        return json.dumps({"overpaid": [], "error": queue_error}).encode()
    return None


def _server(
    allotment: dict[str, object],
    checks: dict[str, bool] = CHECKS_OK,
    queue_error: str | None = None,
) -> Iterator[str]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            lookback = _lookback(self.path, checks, queue_error)
            if lookback is not None:
                body = lookback
            elif self.path.startswith("/api/demo/allotment"):
                body = json.dumps(allotment).encode()
            elif self.path == "/api/health":
                body = json.dumps({"status": "ok"}).encode()
            elif self.path == "/assets/app.js":
                body = b'render("Calculate a SNAP allotment")'
            else:
                body = (
                    b'<html><title>Recount</title><div id="root"></div>'
                    b'<script type="module" src="/assets/app.js"></script></html>'
                )
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()


@pytest.fixture
def good() -> Iterator[str]:
    yield from _server(GOOD)


@pytest.fixture
def off_by_a_dollar() -> Iterator[str]:
    yield from _server({**GOOD, "allotment_cents": 67400})


def test_passes_on_exact_cents(good: str) -> None:
    assert smoke.main([good]) == 0


def test_fails_when_the_amount_is_off_by_a_dollar(off_by_a_dollar: str) -> None:
    results = smoke.checks(off_by_a_dollar)
    assert [name for name, ok, _ in results if not ok] == ["demo allotment is exactly $673.00"]
    assert smoke.main([off_by_a_dollar]) == 1


def test_a_page_without_its_app_script_fails() -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            lookback = _lookback(self.path, CHECKS_OK)
            if lookback is not None:
                body = lookback
            elif self.path.startswith("/api/demo/allotment"):
                body = json.dumps(GOOD).encode()
            elif self.path == "/api/health":
                body = json.dumps({"status": "ok"}).encode()
            else:
                body = b"<html><title>Recount</title></html>"
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        results = smoke.checks(f"http://127.0.0.1:{server.server_port}")
    finally:
        server.shutdown()
    assert [name for name, ok, _ in results if not ok] == ["UI is served"]


@pytest.fixture
def tampered_lookback() -> Iterator[str]:
    yield from _server(GOOD, {"remedies_csv_sha256": False, "totals_equal_summary": True})


def test_a_published_lookback_that_fails_its_checks_fails_the_smoke(tampered_lookback: str) -> None:
    results = smoke.checks(tampered_lookback)
    failed = [name for name, ok, _ in results if not ok]
    assert failed == ["published lookbacks match their hashes and totals"]


@pytest.fixture
def broken_queue() -> Iterator[str]:
    yield from _server(GOOD, CHECKS_OK, "inconclusive.json is missing")


def test_a_broken_caseworker_queue_fails_the_smoke(broken_queue: str) -> None:
    results = smoke.checks(broken_queue)
    failed = [(name, detail) for name, ok, detail in results if not ok]
    assert len(failed) == 1 and "inconclusive.json is missing" in failed[0][1]
