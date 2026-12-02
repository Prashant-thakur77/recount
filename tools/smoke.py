"""Smoke-test a running Recount deployment: exact cents, not just HTTP 200.

    python -m tools.smoke https://recount.example.run.app

Exits 1 with the failed checks listed if any check fails.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

EXPECTED_CENTS = 67300  # golden case G01, the CBPP FY2027 three-person example
FIXTURE = "cbpp-3person-fy2027"


def get(url: str, attempts: int = 5) -> tuple[int, bytes]:
    """GET with a few retries, so a cold start is not mistaken for a failure."""
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "recount-smoke"})
            with urllib.request.urlopen(request, timeout=30) as response:
                return int(response.status), response.read()
        except urllib.error.HTTPError as exc:
            # A fresh deploy can answer 502/503 for a moment: retry server errors, not others.
            if exc.code < 500 or attempt == attempts - 1:
                return int(exc.code), exc.read()
            time.sleep(2 * (attempt + 1))
        except OSError:
            if attempt == attempts - 1:
                raise
            time.sleep(2 * (attempt + 1))
    raise AssertionError("unreachable")


def checks(base: str) -> list[tuple[str, bool, str]]:
    base = base.rstrip("/")
    results: list[tuple[str, bool, str]] = []

    def check(name: str, test: Callable[[], tuple[bool, str]]) -> None:
        try:
            ok, detail = test()
        except Exception as exc:
            ok, detail = False, f"{type(exc).__name__}: {exc}"
        results.append((name, ok, detail))

    def allotment() -> tuple[bool, str]:
        status, body = get(f"{base}/api/demo/allotment?fixture={FIXTURE}")
        data: dict[str, Any] = json.loads(body)
        net30 = any(line["id"] == "SNAP.NET_30PCT" for line in data.get("lines", []))
        ok = (
            status == 200
            and data.get("allotment_cents") == EXPECTED_CENTS
            and data.get("fiscal_year") == 2027
            and net30
        )
        detail = (
            f"HTTP {status}, allotment_cents={data.get('allotment_cents')}, "
            f"fiscal_year={data.get('fiscal_year')}, SNAP.NET_30PCT line={net30}"
        )
        return ok, detail

    def health() -> tuple[bool, str]:
        status, body = get(f"{base}/api/health")
        data = json.loads(body)
        return status == 200 and data.get("status") == "ok", f"HTTP {status}, {data}"

    def ui() -> tuple[bool, str]:
        status, body = get(f"{base}/")
        page = body.decode("utf-8", "replace")
        has_root = '<div id="root">' in page
        scripts = re.findall(r'<script[^>]+src="([^"]+\.js)"', page)
        if status != 200 or not has_root or not scripts:
            return False, f"HTTP {status}, root={has_root}, scripts={scripts}"
        script_status, script = get(f"{base}/{scripts[0].lstrip('/')}")
        renders = b"Calculate a SNAP allotment" in script
        ok = script_status == 200 and renders
        return ok, f"HTTP {status}, script {scripts[0]} HTTP {script_status}, calculator={renders}"

    def lookbacks() -> tuple[bool, str]:
        status, body = get(f"{base}/api/lookbacks")
        appeals = [run["appeal"] for run in json.loads(body)]
        if status != 200 or not appeals:
            return False, f"HTTP {status}, appeals={appeals}"
        failed = []
        for appeal in appeals:
            run_status, run = get(f"{base}/api/lookbacks/{appeal}")
            run_checks = json.loads(run).get("checks", {})
            if run_status != 200 or not run_checks or not all(run_checks.values()):
                failed.append(f"{appeal}: HTTP {run_status} {run_checks}")
            queue_status, queue = get(f"{base}/api/lookbacks/{appeal}/queue")
            queue_error = json.loads(queue).get("error", "no error field")
            if queue_status != 200 or queue_error is not None:
                failed.append(f"{appeal} queue: HTTP {queue_status} {queue_error}")
        return not failed, f"{len(appeals)} published, failed={failed}"

    check("demo allotment is exactly $673.00", allotment)
    check("health is ok", health)
    check("UI is served", ui)
    check("published lookbacks match their hashes and totals", lookbacks)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke-test a Recount deployment.")
    parser.add_argument("base_url")
    args = parser.parse_args(argv)
    results = checks(args.base_url)
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name}  ({detail})")
    failed = [name for name, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} smoke checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
