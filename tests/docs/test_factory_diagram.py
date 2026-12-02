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

# A node is an id followed directly by any Mermaid shape opener, outside a quoted string. The
# quoted-string branch consumes labels first, so text inside a label is never taken for a node.
_NODE_OR_STRING = re.compile(r'"[^"]*"|\b([A-Za-z_]\w*)(\[\[|\[\(|\(\(|\{\{|\[/|\[\\|[\[({>])')
_INLINE_SHAPE = re.compile(
    r'\b([A-Za-z_]\w*)(?:\[\[.*?\]\]|\[\(.*?\)\]|\(\(.*?\)\)|\{\{.*?\}\}|\["[^"]*"\]|\("[^"]*"\)'
    r'|\{"[^"]*"\}|\[[^\]"]*\]|\([^)"]*\)|\{[^}"]*\})'
)
_CLOSERS = {"[": "]", "(": ")", "{": "}", ">": "]"}
# Statement keywords count only as whole words followed by a space, so a node id such as
# `stylist` or `endpoint` is never mistaken for one.
_NOT_NODES = re.compile(r"^\s*(?:%%|(?:classDef|class|style|linkStyle|click|flowchart|graph)\s)")
_NOT_EDGES = re.compile(r"^\s*(?:%%|(?:subgraph|flowchart|graph)\s|end\s*$)")
_REF = re.compile(r"^\s*%%\s*ref\s+([A-Za-z_]\w*):\s*(.+?)\s*$")
_EDGE_ARROW = re.compile(r"\s*(?:-->|-\.->|==>|--\s*\"[^\"]*\"\s*-->|-\.\s*\"[^\"]*\"\s*\.->)\s*")


def text() -> str:
    return DIAGRAM.read_text(encoding="utf-8")


def nodes(source: str | None = None) -> dict[str, str]:
    """Every node and subgraph id with its label, quoted or not."""
    found: dict[str, str] = {}
    for line in (text() if source is None else source).splitlines():
        if _NOT_NODES.match(line):
            continue
        for match in _NODE_OR_STRING.finditer(line):
            node = match.group(1)
            if node is None:
                continue
            rest = line[match.end() :]
            if rest.lstrip().startswith('"'):
                label = rest.lstrip().split('"')[1]
            else:
                label = rest.split(_CLOSERS[match.group(2)[0]])[0]
            found.setdefault(node, label)
    return found


def refs() -> dict[str, str]:
    found: dict[str, str] = {}
    for line in text().splitlines():
        match = _REF.match(line)
        if match:
            assert match.group(1) not in found, f"two refs for {match.group(1)}"
            found[match.group(1)] = match.group(2)
    return found


def edges(source: str | None = None) -> set[tuple[str, str]]:
    found: set[tuple[str, str]] = set()
    for line in (text() if source is None else source).splitlines():
        stripped = line.strip()
        if not stripped or _NOT_EDGES.match(stripped):
            continue
        # An endpoint may define its node inline (`a["A"] --> b(B)`): keep only the id.
        stripped = _INLINE_SHAPE.sub(r"\1", stripped)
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


def test_every_file_path_written_in_a_label_exists() -> None:
    """Labels may name files too (for example docs or workflow paths); those must exist."""
    for node, label in nodes().items():
        for path in re.findall(r"(?<![\w/.])((?:[\w.-]+/)+[\w.-]+\.[A-Za-z]{1,5})\b", label):
            assert (ROOT / path).exists(), f"{node}: label names {path}, which does not exist"


def test_the_parser_sees_unquoted_nodes_and_ignores_label_text() -> None:
    sample = 'a[Plain box] --> b(Round) \n c["calls f(x) inside"] -.-> d{{"hex"}}'
    found = nodes(sample)
    assert set(found) == {"a", "b", "c", "d"}
    assert edges(sample) == {("a", "b"), ("c", "d")}
    keywords = 'stylist["S"] --> endpoint\n  style stylist fill:#fff\nend\nclickhouse[C]'
    assert set(nodes(keywords)) == {"stylist", "clickhouse"}
    assert edges(keywords) == {("stylist", "endpoint")}
    assert found["a"] == "Plain box" and found["c"] == "calls f(x) inside"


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


def test_every_job_in_ci_yml_is_in_the_diagram() -> None:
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
