"""The built wheel carries its parameters and registry and calculates outside the checkout."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv to build the wheel")


@pytest.mark.parametrize("route", ["checkout", "sdist"])
def test_wheel_bundles_data_and_calculates_outside_the_checkout(tmp_path: Path, route: str) -> None:
    dist = tmp_path / "dist"
    if route == "checkout":
        command = ["uv", "build", "--wheel", "--out-dir", str(dist), str(ROOT / "engine")]
        subprocess.run(command, check=True, capture_output=True)
    else:
        command = ["uv", "build", "--sdist", "--out-dir", str(dist), str(ROOT / "engine")]
        subprocess.run(command, check=True, capture_output=True)
        sdist = next(dist.glob("recount_engine-*.tar.gz"))
        command = ["uv", "build", "--wheel", "--out-dir", str(dist), str(sdist)]
        subprocess.run(command, check=True, capture_output=True)
    wheel = next(dist.glob("recount_engine-*.whl"))
    names = zipfile.ZipFile(wheel).namelist()
    assert "recount_engine/data/params/fy2027.json" in names
    assert "recount_engine/data/params/regulatory.json" in names
    assert "recount_engine/data/registry.yaml" in names

    unpacked = tmp_path / "site"
    zipfile.ZipFile(wheel).extractall(unpacked)
    script = (
        "import json, recount_engine\n"
        "from recount_engine import Household, calculate\n"
        "r = calculate(Household(fiscal_year=2027, unit_size=3, earned_income_cents=177900,"
        " dependent_care_cents=5200, shelter_costs_cents=128300, assets_cents=0))\n"
        "print(json.dumps({'file': recount_engine.__file__, 'allotment': r.allotment_cents,"
        " 'excerpts': all(line.excerpt for line in r.lines)}))\n"
    )
    env = {**os.environ, "PYTHONPATH": str(unpacked)}
    out = subprocess.run(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    result = json.loads(out)
    assert result["file"].startswith(str(unpacked))
    assert result["allotment"] == 67300 and result["excerpts"] is True
