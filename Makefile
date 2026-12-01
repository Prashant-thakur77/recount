.DEFAULT_GOAL := help
SHELL := /bin/bash

UV ?= uv
PY := $(UV) run --frozen

.PHONY: help setup lint test verify compare golden skill-tables web e2e registry regs-fetch params eval qc-download serve ledger-verify controls runner runner-dry

help: ## List targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-15s %s\n", $$1, $$2}'

setup: ## Install Python and the Node reference engine
	$(UV) sync --frozen
	cd reference && npm ci
	cd web && npm ci

lint: ## Ruff and mypy
	$(PY) ruff check .
	$(PY) ruff format --check .
	$(PY) mypy

test: ## All unit tests (Python and the TypeScript reference)
	$(PY) pytest
	cd reference && npx tsc --noEmit && npx vitest run

SEED ?= 20270
COUNT ?= 10000
compare: ## Engine vs reference on golden + a seeded corpus (SEED, COUNT)
	$(PY) python -m tools.compare_engines --seed $(SEED) --count $(COUNT)

# TICKET and BASE are read only by the shell, quoted, from the environment; this file never
# expands them, so a value holding make or shell syntax runs nothing here, and golden_check
# validates both. Pass values that come from an issue through the environment
# (TICKET=T-034 make golden): make itself expands anything given on its command line.
golden: ## golden-household-check skill: verify, both goldens, compare (TICKET=T-xxx, BASE=ref)
	@test -n "$$TICKET" || { echo "usage: TICKET=T-034 [BASE=origin/main] make golden" >&2; exit 2; }
	$(PY) python -m tools.skills.golden_check --ticket "$$TICKET" --base "$${BASE:-origin/main}"

# Fixed flags only: other options (--base, --author) go on `python -m factory.runner` directly,
# so no value from the environment or the command line is ever expanded by make here.
runner: ## Factory runner: claim and work one ready-for-agent issue, then exit
	$(PY) python -m factory.runner --once

runner-dry: ## Factory runner dry run: print what one poll would do, change nothing
	$(PY) python -m factory.runner --dry-run --once

skill-tables: ## Regenerate the snap-rules skill's FY tables from engine/params
	$(PY) python -m tools.skills.fy_tables

verify: ## Repository invariants
	$(PY) python -m tools.verify

registry: ## Rebuild regs/registry.yaml from the saved eCFR files
	$(PY) python -m tools.regs.build_registry

ECFR_DATE ?= 2026-11-01
regs-fetch: ## Re-download 7 CFR 273.8, 273.9, 273.10, 273.17 and rebuild the registry
	$(PY) python -m tools.regs.fetch_ecfr --date $(ECFR_DATE)
	$(PY) python -m tools.regs.build_registry

params: ## Rebuild FY2027 (COLA memo) and FY2024 (QC Appendix F) parameters, then validate
	$(PY) python -m tools.params.cola_memo build
	$(PY) python -m tools.params.appendix_f build
	$(PY) python -m tools.params.validate engine/params/fy2027.json engine/params/fy2024.json

# Targets below belong to later tickets. They fail loudly until those tickets land.
eval: ## Regenerate evals/results/*.json (E1 needs make qc-download first)
	$(PY) python -m evals.e1_qc_fidelity
	$(PY) python -m tools.compare_engines --seed $(SEED) --count $(COUNT) --out evals/results/engine_vs_reference.json

qc-download: ## Download the USDA QC FY2024 file, verify its checksum, unpack to data/qc/raw
	$(PY) python -m tools.qc.download

web: ## Type-check and build the web UI into web/dist
	cd web && npm run build

e2e: web ## Browser tests: the real API serving the built UI (needs: npx playwright install chromium)
	cd web && npx playwright test

serve: web ## Build the UI, then run the API serving it on http://127.0.0.1:8000
	$(PY) uvicorn api.main:app --reload

ledger-verify: ## Re-hash the remedy ledger chain
	@echo "make ledger-verify: not implemented yet (T-021)" >&2; exit 2

controls: ## Run the gate-control eval
	@echo "make controls: not implemented yet (T-031)" >&2; exit 2
