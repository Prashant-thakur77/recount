"""The `make runner` and `make runner-dry` targets and the README section that documents them."""

from __future__ import annotations

import os
import re
import subprocess

import pytest

from factory import runner

ROOT = runner.ROOT


def _make(*args: str) -> str:
    env = {key: value for key, value in os.environ.items() if key != "UV"}
    done = subprocess.run(
        ["make", "-s", "-C", str(ROOT), *args],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout


def _readme_section() -> str:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    match = re.search(r"^## Factory runner\n(.*?)(?=^## |\Z)", readme, re.M | re.S)
    assert match, "README.md has no '## Factory runner' section"
    return match.group(1)


def _runner_help(capsys: pytest.CaptureFixture[str]) -> str:
    with pytest.raises(SystemExit) as stop:
        runner.main(["--help"])
    assert stop.value.code == 0
    return capsys.readouterr().out


@pytest.mark.parametrize(
    ("target", "flags"),
    [("runner", "--once"), ("runner-dry", "--dry-run --once")],
)
def test_make_target_runs_the_runner_through_the_uv_prefix(target: str, flags: str) -> None:
    recipe = _make("-n", target).strip().splitlines()
    assert recipe == [f"uv run --frozen python -m factory.runner {flags}"]


def test_make_help_lists_both_runner_targets() -> None:
    listed = {
        line.split(maxsplit=1)[0]: line.split(maxsplit=1)[1]
        for line in _make("help").splitlines()
        if line.strip()
    }
    assert listed["runner"].strip()
    assert listed["runner-dry"].strip()


def test_runner_targets_are_phony() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    phony = re.search(r"^\.PHONY:(.*)$", makefile, re.M)
    assert phony and {"runner", "runner-dry"} <= set(phony.group(1).split())


def test_readme_section_names_both_targets_and_the_documented_options() -> None:
    section = _readme_section()
    for text in ("make runner", "make runner-dry", "--base", "--author", "ready-for-agent"):
        assert text in section


def test_every_option_the_readme_names_exists_in_the_runner_help(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # `--frozen` belongs to the `uv run --frozen` prefix, not to the runner.
    section = _readme_section().replace("uv run --frozen ", "")
    options = set(re.findall(r"(?<![\w-])--[a-z][a-z-]*", section))
    assert options, "the Factory runner section names no options"
    accepted = set(re.findall(r"(?<![\w-])--[a-z][a-z-]*", _runner_help(capsys)))
    assert options <= accepted, f"not runner options: {sorted(options - accepted)}"
