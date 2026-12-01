.DEFAULT_GOAL := help
SHELL := /bin/bash

UV ?= uv
PY := $(UV) run --frozen

.PHONY: help setup lint test verify registry regs-fetch params eval qc-download serve ledger-verify controls

help: ## List targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-15s %s\n", $$1, $$2}'

setup: ## Install Python tooling (Node parts arrive with T-005 and T-008)
	$(UV) sync --frozen

lint: ## Ruff and mypy
	$(PY) ruff check .
	$(PY) ruff format --check .
	$(PY) mypy

test: ## All unit tests
	$(PY) pytest

verify: ## Repository invariants
	$(PY) python -m tools.verify

registry: ## Rebuild regs/registry.yaml from the saved eCFR files
	$(PY) python -m tools.regs.build_registry

ECFR_DATE ?= 2026-11-01
regs-fetch: ## Re-download 7 CFR 273.8, 273.9, 273.10, 273.17 and rebuild the registry
	$(PY) python -m tools.regs.fetch_ecfr --date $(ECFR_DATE)
	$(PY) python -m tools.regs.build_registry

params: ## Rebuild engine/params/fy2027.json from the stored USDA memo, then validate it
	$(PY) python -m tools.params.cola_memo build
	$(PY) python -m tools.params.validate engine/params/fy2027.json

# Targets below belong to later tickets. They fail loudly until those tickets land.
eval: ## Regenerate evals/results/*.json
	@echo "make eval: not implemented yet (T-011, T-027 to T-031)" >&2; exit 2

qc-download: ## Download the USDA QC FY2024 file and check its checksum
	@echo "make qc-download: not implemented yet (T-010)" >&2; exit 2

serve: ## Run the API and UI locally
	@echo "make serve: not implemented yet (T-007, T-008)" >&2; exit 2

ledger-verify: ## Re-hash the remedy ledger chain
	@echo "make ledger-verify: not implemented yet (T-021)" >&2; exit 2

controls: ## Run the gate-control eval
	@echo "make controls: not implemented yet (T-031)" >&2; exit 2
