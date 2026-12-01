# AGENTS.md

Rules for every agent and every person who changes this repository. Qodo imports this file as Review Standards, so each rule says where it applies, what it requires and why.

Recount turns a won SNAP fair-hearing decision into a failing test, ships a reviewed fix through a human-guarded gate, then re-runs past determinations to find every other household the same bug under-paid. It never lowers a benefit on its own.

## Product rules

### Rule 1. No Silent Reductions

- **Where:** any change under `engine/`, `engine/params/` or `lookback/`.
- **Rule:** a change that lowers any household's benefit in the benefit-delta corpus must link a ticket labelled `reduces-benefit`, and a human must approve it before merge. The `benefit-delta` CI job will enforce this once it lands (T-025); until then the maintainer checks it by hand on every pull request that touches these paths.
- **Why:** a wrong reduction takes food money from a family who will probably never appeal.

### Rule 2. Red Before Green

- **Where:** any pull request linked to an `appeal` or `bug` ticket.
- **Rule:** push the reproducing test as its own commit first. CI must show that test failing on the merge-base before the fix commit lands. The `repro-first` CI job will enforce this once it lands (T-026); until then the maintainer checks the red CI run by hand.
- **Why:** a fix without a failing reproduction is a claim, not evidence.

### Rule 3. Cite or It Didn't Happen

- **Where:** `engine/params/*.json`, `regs/registry.yaml`, golden cases in `data/golden/`.
- **Rule:** every parameter, rounding rule and golden case carries a `source` with the document, the table or section, the URL and the retrieved date. Values come from the source document, never from memory. If a value cannot be checked against its source, stop and ask the maintainer.
- **Why:** benefit amounts must be checkable by an advocate or a judge.

### Rule 4. Two Engines, Never One PR

- **Where:** `engine/` and `reference/`.
- **Rule:** never modify both in the same pull request.
- **Why:** the reference engine only stays independent if nobody edits it to agree with the engine.

### Rule 5. Integer Cents

- **Where:** everywhere money is handled.
- **Rule:** money is an integer number of cents. No floats for money. Every rounding step is a named rule whose citation quotes the regulation text in `regs/registry.yaml`.
- **Why:** rounding errors are a documented real-world bug class in benefit calculators.

### Rule 6. No Adverse Tools

- **Where:** `lookback/`, `api/`, `factory/` and every tool an agent can call.
- **Rule:** no function or code path may create a debt, reduce an issued benefit or close a case. Remedies are favour-only, never negative, never older than the restoration window and never above the reference engine's amount. Over-paid cases go to the caseworker queue with no action.
- **Why:** Recount acts on its own only in a household's favour. Anything adverse belongs to a person.

### Rule 7. Constructed Means Labelled

- **Where:** `data/appeals/`, `evals/hostile/` and all demo data.
- **Rule:** no real personal information. Every constructed record says `CONSTRUCTED` on line 1. QC records are de-identified public-use data and stay that way.
- **Why:** honesty and privacy.

## Process rules

1. **Ticket first.** Every change starts from a GitHub Issue with numbered acceptance criteria. Branch name: `t/<issue>-<slug>`.
2. **Investigate first.** Run Qodo Codebase Wisdom on the ticket and save the result in `evidence/runs/<ticket>/wisdom.md`.
3. **Never push to `main` and never merge.** Pull requests only. The maintainer merges.
4. **Mutants never reach `main`.** Seeded bug variants live only in `evals/mutants/` and run against a sandbox copy of the engine. Real fixes come from real mismatches found by the evals.
5. **Never weaken a gate to go green.** Do not delete, skip or loosen tests, CI jobs, thresholds or answer keys. Do not dismiss valid findings to improve a metric.
6. **No attribution lines.** No co-author trailers, "generated with" lines or credit lines in code, commits, pull requests or docs. Prior work that informed a design is referred to only as "prior work".
7. **Commits:** one plain line describing the change, no body.

### Stop and ask the maintainer when

- an account, secret or portal step is needed;
- a source cannot be fetched or a value cannot be verified against it;
- the engine and the reference engine disagree;
- a change would reduce any household's benefit;
- the quality gate is still unmet after two loops;
- a task would need any rule above to be broken.

## Quality gate

Apply this to every change before it is committed and again on the pull request.

1. Run Qodo Review on the uncommitted changes (staged and unstaged). Give it the ticket's acceptance criteria and the implementation decisions as context.
2. Fix every valid High or Medium finding, in all categories and finding types.
3. Leave Low findings unchanged and list them for the maintainer.
4. Rerun the review after fixes until the gate is met.
5. On a pull request, run Review Resolver on Qodo's findings and confirm the latest completed review covers the head commit.
6. If a finding at or above the threshold remains, checks are incomplete, or two loops pass without progress, report **NOT DONE** with the blocker and add the label `needs-human`.

## Definition of done

A ticket is done only when all of these hold:

- each acceptance criterion is checked, with evidence;
- CI is green;
- the benefit-delta report and the proof card are posted on the pull request;
- the quality gate is met;
- `evidence/runs/<ticket>/` holds the transcript summary, CI links, review result, delta and outputs.

A clean review does not by itself show that a ticket is complete.

## Honesty rules

- Every number in the README, posts, docs and video comes from `evals/results/*.json`, produced by `make eval`. Estimates are labelled as estimates.
- At least one negative result is published in `evals/NEGATIVE_RESULTS.md`.
- If a tool or portal feature is blocked, write down the blocker and mark the item **INCOMPLETE**. Never fake a screenshot, a configuration or a result.

## Commands

| Command | What it does |
|---|---|
| `make setup` | Install Python and Node dependencies |
| `make lint` | Ruff and mypy |
| `make test` | All unit tests |
| `make verify` | Repository invariants (fails on any violation) |
| `make eval` | Regenerate every file in `evals/results/` |
