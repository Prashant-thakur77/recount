# T-039 investigation (Codebase Wisdom)

Ticket: https://github.com/Prashant-thakur77/recount/issues/61
Tools: Qodo CLI 2.9.1 read tools (`codebase list-prs`, `codebase grep`), run before any change, on `t/30-factory-diagram` (this ticket's base and starting point) and `t/34-lookback`, plus the local Makefile, README and `factory/runner.py`.

## What exists

- `factory/runner.py` (T-035-runner, PR #41) is started only as `python -m factory.runner`; its docstring lists `--dry-run --once`, `--once` and the polling form. `codebase grep` for `factory.runner|make runner` on `t/30-factory-diagram` finds no Makefile target and no README mention, only the SPEC, the diagram, the prompts, the tests and the T-035 dry-run evidence.
- The runner's options (`factory/runner.py`, `main`): `--repo`, `--base` (default `main`, must be a plain git ref), `--root`, `--worktrees`, `--dry-run`, `--once`, `--interval`, `--agent-timeout`, `--author` (repeatable; default the repository owner).
- Makefile targets all run Python as `$(PY) python -m ...`, with `PY := $(UV) run --frozen`, and document themselves with `name: ## description`; `make help` lists every line matching `^[a-z-]+:.*## `. Later branches add a target the same way (`t/34-lookback`, `Makefile:69`, `lookback: ## ...`).
- `tests/skills/test_golden_check.py` (T-034) checks that make never expands a value from the environment (`make -n` with a hostile `$(shell ...)` value). That review history is the reason for `TICKET=... make golden`.

## Decisions taken from this

1. `runner` and `runner-dry` have fixed recipes with no variable pass-through, so no value reaches make's expansion; options such as `--base` and `--author` are shown in the README on the direct `python -m factory.runner` command.
2. Both targets go into `.PHONY` and carry a `##` description so `make help` lists them.
3. A test reads `make -n` output for both targets, checks `make help`, and checks that every `--option` named in the README's Factory runner section is accepted by the runner's parser (AC 2).
4. No change to `factory/runner.py` or any other behaviour (AC 3). Nothing under `engine/`, `reference/` or `engine/params/` changes, so the golden-household and QC fidelity skills do not apply.
