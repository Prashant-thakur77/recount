"""The Docker build context holds the published lookback files and nothing else of evidence/.

Docker applies .dockerignore per file, so `!` exceptions re-include files inside an excluded
tree. This builds a throwaway image from the real context with the real ignore file and lists
what arrived, so the claim is checked by Docker itself rather than argued.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PUBLISHED = {
    "lookback.json",
    "caseworker-queue.json",
    "inconclusive.json",
    "disagreements.json",
    "needs-verification.json",
}


def _docker_works() -> bool:
    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "info"], capture_output=True).returncode == 0


@pytest.mark.skipif(not _docker_works(), reason="needs a working docker")
def test_the_build_context_carries_exactly_the_published_lookback_files(tmp_path: Path) -> None:
    dockerfile = tmp_path / "Dockerfile.context"
    dockerfile.write_text(
        "FROM busybox:1.36\nCOPY evidence/runs /runs\nRUN find /runs -type f | sort\n", "utf-8"
    )
    result = subprocess.run(
        ["docker", "build", "--no-cache", "--progress=plain", "-f", str(dockerfile), str(ROOT)],
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    found = {line.split("/runs/", 1)[1].split()[0] for line in result.stderr.splitlines()
             if "/runs/" in line and "COPY" not in line and "find" not in line}  # fmt: skip
    runs = sorted(p.parent for p in (ROOT / "evidence" / "runs").glob("A-*/lookback.json"))
    assert runs, "no published runs to check"
    # Every published file that a run has (older runs predate some of them) ships, and no other.
    expected = {f"{run.name}/{name}" for run in runs for name in PUBLISHED if (run / name).exists()}
    expected |= {f"{run.name}/remedies-{run.name}.csv" for run in runs}
    assert found == expected
