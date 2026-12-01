"""docs/factory.mmd matches the real gates: every node names what implements it, or says planned."""

from __future__ import annotations

import itertools
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
DIAGRAM = ROOT / "docs" / "factory.mmd"
WORKFLOWS = ROOT / ".github" / "workflows"

# The stages the ticket names, in order, and the CI jobs it names (T-037 criterion 1).
MAIN_CHAIN = (
    "ticket",
    "runner",
    "wisdom",
    "red",
    "implement",
    "localqodo",
    "gate",
    "pr",
    "qodopr",
    "resolver",
    "ci",
    "guard",
    "merge",
    "deploy",
    "smoke",
)
REQUIRED_JOBS = {
    "lint-types",
    "unit",
    "invariants",
    "engine-vs-reference",
    "e2e",
    "benefit-delta",
    "repro-first",
}

_NODE = re.compile(r'^\s*([A-Za-z_][\w]*)\s*(?:\["|\{"|\("|\[\(")(.+?)(?:"\]|"\}|"\)|"\)\])\s*$')
_SUBGRAPH = re.compile(r'^\s*subgraph\s+([A-Za-z_]\w*)\s*\["(.+)"\]\s*$')
_REF = re.compile(r"^\s*%%\s*ref\s+([A-Za-z_]\w*):\s*(.+?)\s*$")
_EDGE_ARROW = re.compile(r"\s*(?:-->|-\.->|==>|--\s*\"[^\"]*\"\s*-->|-\.\s*\"[^\"]*\"\s*\.->)\s*")


def text() -> str:
    return DIAGRAM.read_text(encoding="utf-8")


def nodes() -> dict[str, str]:
    found: dict[str, str] = {}
    for line in text().splitlines():
        if line.strip().startswith("%%"):
            continue
        match = _NODE.match(line) or _SUBGRAPH.match(line)
        if match:
            found[match.group(1)] = match.group(2)
    return found


def refs() -> dict[str, str]:
    found: dict[str, str] = {}
    for line in text().splitlines():
        match = _REF.match(line)
        if match:
            assert match.group(1) not in found, f"two refs for {match.group(1)}"
            found[match.group(1)] = match.group(2)
    return found


def edges() -> set[tuple[str, str]]:
    found: set[tuple[str, str]] = set()
    for line in text().splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(("%%", "subgraph", "end", "flowchart")):
            continue
        parts = _EDGE_ARROW.split(stripped)
        if len(parts) < 2 or any(not re.fullmatch(r"[A-Za-z_]\w*", p) for p in parts):
            continue
        found.update(itertools.pairwise(parts))
    return found


def workflow_jobs() -> set[str]:
    jobs: set[str] = set()
    for path in sorted(WORKFLOWS.glob("*.yml")):
        data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
        jobs.update(data.get("jobs", {}))
    return jobs


def test_it_is_a_mermaid_flowchart() -> None:
    lines = [
        ln.strip() for ln in text().splitlines() if ln.strip() and not ln.strip().startswith("%%")
    ]
    assert lines[0] == "flowchart TD"
    opened = sum(1 for ln in lines if ln.startswith("subgraph "))
    assert opened == sum(1 for ln in lines if ln == "end")


def test_every_node_has_exactly_one_ref_and_every_ref_a_node() -> None:
    missing = set(nodes()) - set(refs())
    stray = set(refs()) - set(nodes())
    assert not missing, f"nodes without a ref comment: {sorted(missing)}"
    assert not stray, f"refs for nodes that do not exist: {sorted(stray)}"


def test_every_file_a_node_names_exists() -> None:
    for node, ref in refs().items():
        if ref.startswith(("job ", "planned")):
            continue
        assert (ROOT / ref).is_file(), f"{node}: {ref} does not exist"


def test_every_ci_job_in_the_diagram_exists_or_is_marked_planned() -> None:
    real = workflow_jobs()
    labels = nodes()
    for node, ref in refs().items():
        job = re.search(r"\bjob ([\w-]+)$", ref)
        if job is None:
            continue
        name = job.group(1)
        if ref.startswith("planned"):
            assert "planned" in labels[node], f"{node}: a planned job must say so in its label"
            assert name not in real, f"{name} now exists in .github/workflows: drop 'planned'"
        else:
            assert name in real, f"{node}: job {name} is not in .github/workflows/*.yml"
            assert name in labels[node].lower(), f"{node}: the label should name job {name}"


def test_the_diagram_names_every_job_the_ticket_requires() -> None:
    named = {
        m.group(1)
        for ref in refs().values()
        if (m := re.search(r"\bjob ([\w-]+)$", ref)) is not None
    }
    assert named >= REQUIRED_JOBS, sorted(REQUIRED_JOBS - named)


def test_every_job_ci_runs_on_a_pull_request_is_in_the_diagram() -> None:
    ci = yaml.safe_load((WORKFLOWS / "ci.yml").read_text(encoding="utf-8"))
    named = {m.group(1) for ref in refs().values() if (m := re.search(r"\bjob ([\w-]+)$", ref))}
    missing = set(ci["jobs"]) - named
    assert not missing, f"CI jobs missing from docs/factory.mmd: {sorted(missing)}"


def test_every_planned_node_says_planned_in_its_label() -> None:
    labels = nodes()
    for node, ref in refs().items():
        if ref.startswith("planned"):
            assert "planned" in labels[node].lower(), node
        else:
            assert "planned" not in labels[node].lower(), f"{node} is implemented: drop 'planned'"


def test_the_flow_runs_from_ticket_to_smoke_test_in_order() -> None:
    graph = edges()
    for earlier, later in itertools.pairwise(MAIN_CHAIN):
        if earlier == "gate":
            assert ("gate", "pr") in graph
            continue
        assert (earlier, later) in graph, f"missing edge {earlier} --> {later}"
    assert ("gate", "stop") in graph
    assert ("merge", "lookback") in graph


@pytest.mark.parametrize("planned", ["lookback", "qodoguard", "delta", "repro"])
def test_what_is_not_built_yet_is_marked_planned(planned: str) -> None:
    assert refs()[planned].startswith("planned")
