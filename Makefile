.DEFAULT_GOAL := help
SHELL := /bin/bash

UV ?= uv
PY := $(UV) run --frozen

.PHONY: help setup lint test verify compare e2 golden skill-tables web e2e registry regs-fetch params eval e6 e6-run qc-download serve port-check browsers ledger-verify lookback lookback-proposed controls e3-key e3 runner runner-dry

help: ## List targets
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-15s %s\n", $$1, $$2}'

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

e2: ## E2: engine vs reference vs the policyengine-us oracle (eval-only "oracle" group)
	$(PY) --group oracle python -m evals.e2_oracle --seed $(SEED) --count $(COUNT)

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
eval: ## Regenerate evals/results/*.json (E1 and E3 need make qc-download first; E2 installs the oracle group)
	$(PY) python -m evals.e1_qc_fidelity
	$(PY) python -m tools.compare_engines --seed $(SEED) --count $(COUNT) --out evals/results/engine_vs_reference.json
	$(PY) --group oracle python -m evals.e2_oracle --seed $(SEED) --count $(COUNT)
	$(PY) python -m evals.e6_llm_baseline score
	$(MAKE) e3

e6: ## Score E6 from the committed LLM answers in evals/e6 (no model calls; needs make qc-download)
	$(PY) python -m evals.e6_llm_baseline score

LLM_CLI ?= claude
LLM_MODEL ?= claude-opus-5-5
LLM_CONCURRENCY ?= 2
e6-run: ## Ask the LLM about every sampled E6 unit not yet answered (LLM_CLI, LLM_MODEL), then score
	$(PY) python -m evals.e6_llm_baseline run --cli $(LLM_CLI) --model $(LLM_MODEL) --concurrency $(LLM_CONCURRENCY)
	$(PY) python -m evals.e6_llm_baseline score

qc-download: ## Download the USDA QC FY2024 file, verify its checksum, unpack to data/qc/raw
	$(PY) python -m tools.qc.download

web: ## Type-check and build the web UI into web/dist
	cd web && npm run build

browsers: ## Install the Chromium build the e2e tests use (the Playwright version web/ locks)
	cd web && npx playwright install chromium

e2e: web ## Browser tests: the real API serving the built UI (run make browsers once first)
	cd web && npx playwright test

PORT ?= 8000
export PORT
port-check:
	@case "$$PORT" in ''|*[!0-9]*) echo "PORT must be a number, got '$$PORT'" >&2; exit 2;; esac

# The port is checked before the build starts, even under make -j: the build is run from the recipe.
serve: port-check ## Build the UI, then run the API on http://127.0.0.1:8000 (PORT=...) with --reload
	$(MAKE) web
	$(PY) uvicorn api.main:app --reload --port "$$PORT"

LEDGER ?= data/lookback/ledger.jsonl
ledger-verify: ## Re-hash the lookback ledger chain (LEDGER=path)
	$(PY) python -m lookback.cli ledger verify $(LEDGER)

APPEAL ?= A-001
RELEASES ?= engine-v0.0.1 engine-v0.1.0 engine-v0.2.0
FIXED ?= engine-v0.2.0
APPEAL_LEDGER ?= evidence/appeals/$(APPEAL)/appeal-ledger.jsonl
LOOKBACK = $(PY) python -m lookback.run --appeal $(APPEAL) --seed 20240930 --as-of 2024-10-15 \
	--releases $(RELEASES) --fixed $(FIXED)
lookback: ## Preview the lookback for an appeal before its fix is merged (APPEAL=A-001); proposes nothing
	$(LOOKBACK) --preview $(if $(wildcard $(APPEAL_LEDGER)),--appeal-ledger $(APPEAL_LEDGER))
	$(PY) python -m lookback.cli ledger verify evidence/runs/$(APPEAL)/ledger.jsonl
	gzip -nkf evidence/runs/$(APPEAL)/ledger.jsonl

lookback-proposed: ## After a person merges the fix: propose remedies, record the appeal's moves
	$(LOOKBACK) --appeal-ledger $(APPEAL_LEDGER)
	$(PY) python -m lookback.cli ledger verify evidence/runs/$(APPEAL)/ledger.jsonl
	$(PY) python -m lookback.cli ledger verify $(APPEAL_LEDGER)
	gzip -nkf evidence/runs/$(APPEAL)/ledger.jsonl

E3_RUN ?= e3-r1
e3-key: ## Build the E3 answer keys into data/answer_keys (writes the hash file only if absent)
	$(PY) python -m evals.answer_key --run $(E3_RUN)

e3: ## E3: rebuild the answer keys, check them against the committed hashes, run the lookback on every mutant
	$(PY) python -m evals.answer_key --run $(E3_RUN) --check
	$(PY) python -m evals.e3_lookback --run $(E3_RUN)

controls: ## Run the gate-control eval
	@echo "make controls: not implemented yet (T-031)" >&2; exit 2
