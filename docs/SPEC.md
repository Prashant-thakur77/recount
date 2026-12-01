# Recount specification

The product and engineering spec that tickets are written from. Section numbers match the backlog references in issues.

## 3. Product spec

### 3.1 People

- **Advocate (primary user):** a legal-aid or benefits advocate who has just won a client's SNAP fair hearing. Wants: the fix to reach everyone in the same situation, and proof that it did.
- **Caseworker or reviewer:** owns anything adverse (overpayments, closures). Recount routes these to them and never acts on them.
- **Maintainer (you):** approves anything in guarded paths, decides disagreements, and merges.

### 3.2 Why it matters (context for README, posts and video)

- The FY2024 national SNAP payment error rate was **10.93%** ([USDA FNS](https://www.fns.usda.gov/newsroom/fns-0003.25)). USDA's state table splits each state's rate into over-payments and under-payments.
- In Colorado, about **111,500** SNAP denials, cuts and overpayment claims led to **262 hearings (~0.2%)**, according to Colorado Center on Law and Policy figures. Most people never appeal.
- Federal rules restore lost benefits for no more than **12 months**, counted back from a dated event: the household's request for restoration, a fair-hearing request, or the agency's discovery or notification of the loss (7 CFR 273.17(a), (b), (c)(2)).

### 3.3 User stories with acceptance criteria (these become the tickets in section 10)

1. **Calculate with receipts.** *As an advocate, I enter a household and see the allotment with a line-by-line explanation.* AC:
   - Every line shows the amount, the rule ID and a verbatim regulation excerpt from the registry.
   - The total equals the API's `allotment_cents`.
   - Units the federal formula can't settle (state-option standard utility allowance, MFIP, SSI-CAP) return `INCONCLUSIVE` with a reason, never a guess.
2. **Log a won appeal.** *As an advocate, I record a decision: household, disputed line, the decision text, the amount the decision says is correct, and the regulation cited.* AC: a GitHub Issue is created from the `appeal` form with numbered acceptance criteria and the labels `appeal` and `ready-for-agent`, and the appeal's state is `intake`.
3. **See the fix move.** *As an advocate, I see each appeal's state: triage, reproduce (CI red), fix PR, Qodo review, guard, merged, lookback, remedies proposed.* AC: the state comes from the GitHub, CI and ledger state machine; any illegal transition is refused and logged.
4. **Who else?** *As an advocate, after merge I see every household the same bug under-paid, with the dollar amount per month inside the restoration window.* AC:
   - The amounts equal (fixed engine − issued) for each affected month, inside that household's 12-month window as defined in section 6, step 3.
   - The reference engine agrees on every row.
   - The over-paid count is shown, but those cases are routed to the caseworker queue with no action taken.
5. **No silent reductions.** *As a caseworker, any change that would lower any household's benefit reaches me before it ships.* AC: the CI benefit-delta job fails if any household in the corpus loses money, unless the PR's linked ticket carries `reduces-benefit` and a human approved it.
6. **Prove it.** *As a judge, I can run one command and see every number.* AC: `make eval` regenerates `evals/results/*.json`, the `/reliability` page reads them, and the README numbers match those files exactly.
7. **Trust the chain.** *As an auditor, I can verify nothing was edited after the fact.* AC: `recount ledger verify` re-hashes the chain and reports the first broken link, if any.
8. **Ask Recount.** *As an advocate, I ask "why is this household's benefit $X?"* AC:
   - The answer comes from the engine's explanation tool.
   - The model never does arithmetic: with the tool disabled, it declines (the same behaviour prior work reported).

### 3.4 Non-goals (say these out loud in the README)

- Recount is not an eligibility determination system and not legal advice.
- It never reduces a benefit, creates a debt or closes a case. No agent tool exists for those actions.
- It uses no real PII. QC data is de-identified public-use data, and all names in demos are invented and labelled as constructed.

---

## 4. Rules engine spec

### 4.1 The formula (regular-rules units, 48 states and DC)

0. **Asset test:** countable resources ≤ the asset limit for the fiscal year (higher when a member is elderly or disabled). Broad-based categorical eligibility often removes the asset test, so when assets are not supplied or a state option decides the result, return INCONCLUSIVE with the reason; never assume a unit passes.
1. **Gross income test:** gross ≤ 130% of poverty for the unit size. Elderly or disabled units are exempt. Broad-based categorical eligibility (BBCE) varies by state and is a parameter; when it decides the result, return INCONCLUSIVE.
2. **Deductions:**
   - Standard deduction, by unit size.
   - Earned income deduction, 20% of earnings ([CBPP](https://www.cbpp.org/research/food-assistance/a-quick-guide-to-snap-eligibility-and-benefits); rounding per the QC tech doc: "rounded down", to verify).
   - Dependent care.
   - Legally obligated child support.
   - Medical costs above $35/month for an elderly or disabled member.
   - Excess shelter: shelter costs above 50% of income after the other deductions, capped unless the unit has an elderly or disabled member.
   - Homeless shelter deduction. A unit taking it gets no excess shelter deduction (QC tech doc).
3. **Net income** = gross − total deductions, floored at 0. **Net test:** net ≤ 100% of poverty.
4. **Allotment** = maximum allotment for the unit size − 30% of net income. Apply the minimum benefit for 1–2 person units, and floor at 0 ([CBPP](https://www.cbpp.org/research/food-assistance/a-quick-guide-to-snap-eligibility-and-benefits); the [QC FAQ](https://snapqcdata.net/sites/default/files/SNAP-QC-FAQs.pdf) describes the same rule).
5. **Rounding:** store every money value as **integer cents**. Every rounding step (30% of net income, the earned income deduction, income limits) gets its own rule ID with a cited regulation line, **taken from eCFR 7 CFR 273.10, not from memory**. A published rounding fix in an open-source benefits model shows that getting these wrong is a real bug class.

### 4.2 FY2027 parameters (48 states and DC, effective 1 Oct 2026 – 30 Sep 2027)

Source: the [USDA FY2027 COLA memo](https://www.usda.gov/sites/default/files/guidance-documents/fna.snap-cola2027.pdf). Copy each value with a `source` field. Re-verify against the PDF in the build; a CI invariant fails if any value lacks a source.

| Unit size | Gross 130% | Net 100% | Max allotment | Standard deduction |
|---|---|---|---|---|
| 1 | $1,729 | $1,330 | $306 | $217 |
| 2 | $2,345 | $1,804 | $562 | $217 |
| 3 | $2,960 | $2,277 | $808 | $217 |
| 4 | $3,575 | $2,750 | $1,023 | $229 |
| 5 | $4,191 | $3,224 | $1,217 | $268 |
| 6 | $4,806 | $3,697 | $1,463 | $308 |
| 7 | $5,421 | $4,170 | $1,616 | $308 |
| 8 | $6,037 | $4,644 | $1,841 | $308 |
| Each additional | +$616 | +$474 | +$225 (sizes 9–17) | $308 |

Other values from the memo:
- Units of 18 or more: maximum allotment **$3,887**. The cap comes from the 2025 reconciliation law, per CBPP.
- **Minimum benefit:** $25 (units of 1–2).
- **Excess shelter cap:** $769.
- **Homeless shelter deduction:** $205.66.
- **Asset limits:** $3,000, or $4,750 with an elderly or disabled member.
- **165% table** (for elderly or disabled members who form a separate household): 1 → $2,195 … 8 → $7,662, +$781 each.
- Alaska, Hawaii, Guam and the US Virgin Islands have their own tables in the memo. Build them as separate parameter sets or return INCONCLUSIVE.

### 4.3 FY2024 parameters (needed for the real-data eval)

The QC FY2024 records were calculated under FY2024 rules. Build `engine/params/fy2024.json` from the **FY2024 QC technical documentation, Appendix F**:
- F.1 and F.2: income screens.
- F.3: deductions.
- F.5 and F.6: maximum and minimum benefits.
- F.7: standard utility allowances by state.

The tech doc text confirms FY2024 values including a **homeless deduction of $179.66**, assets of **$2,750/$4,250**, and an error tolerance of **$56**. CBPP's FY2024 figures can serve as a cross-check:
- Standard deduction: $198 for 1–3 people, $208 for 4, $244 for 5, $279 for 6+.
- Shelter cap: $672.
- Maximum allotment for 3: $766.
- Minimum benefit: $23.

The engine takes `fiscal_year` as an input and never hard-codes a year. Behind this is the **real bug class prior work reported**: a public rules engine silently reused last year's amounts.

### 4.4 Explanation format

```json
{
  "fiscal_year": 2027, "unit_size": 3, "status": "ELIGIBLE|INELIGIBLE|INCONCLUSIVE",
  "allotment_cents": 61200,
  "lines": [
    {"id": "SNAP.STD_DED", "label": "Standard deduction", "amount_cents": -21700,
     "rule": "7CFR273.9(d)(1)", "excerpt_id": "REG-273.9-d-1", "param": "fy2027.standard_deduction[3]"}
  ],
  "inconclusive_reasons": []
}
```

The explanation may cite only `excerpt_id`s that exist in `regs/registry.yaml`, and CI checks this. That registry is the "curated registry so it cannot invent sources" pattern.

---

## 5. Ground truth and data

### 5.1 Four independent checks on the money

1. **Golden households** (`data/golden/households.yaml`): hand-built cases from CBPP worked examples and USDA examples. Each has `expected_cents`, the source URL and the fiscal year. Required: 100% exact match.
2. **TypeScript reference engine** (`reference/`): written separately, in another language and style, from the same spec. CI diffs it with the Python engine on golden cases plus a property-based random corpus (10k households from a seeded generator). Any disagreement fails CI.
3. **USDA QC FY2024 microdata (E1):**
   - Download the CSV and checksum the zip.
   - Filter to regular-rules units (drop MFIP and standard-benefit SSI-CAP; the tech doc says those can't be recomputed with the federal formula).
   - Map the QC variables to engine inputs: `FSUSIZE`/`CERTHHSZ`, `FSEARN`, `FSUNEARN`, `FSERNDED`, `FSSTDDED`, `FSDEPDED`, `FSCSDED`, `FSMEDEXP`/`FSMEDDED`, `FSSLTEXP`/`FSSLTDED`, `HOMELESS_DED`, `FSNETINC`, `FSNELDER`, `FSNDIS`, `STATE`, `CAT_ELIG`, plus the benefit field. **Read the Chapter V codebook for exact names**: the excerpt read here was partial, and the FAQ and tech doc disagree on whether the constructed benefit is `FSBEN`.
   - Report: exact-match rate, within-$5 rate (the tech doc reconciles to within $5), and a breakdown of mismatches by cause.
   - Yardstick: prior work reported 99.0% agreement on 42,327 FY2024 households.
4. **Independent open-source microsimulation oracle (E2, eval-only):** compute the same golden and synthetic households for FY2027 and report agreement. Every disagreement is triaged into `evals/disagreements.md` as an engine bug, an oracle bug or a modelling difference. Disagreements go to a human.

### 5.2 The historical-determinations ledger (for lookback)

1. Take the QC FY2024 regular-rules units as the caseload.
2. Create a 12-month issuance history per unit with a **seeded** income-variation generator (`tools/history_gen.py --seed <published>`).
3. "Issue" each month using the engine **at the commit that had the bug**: real git history, from tagged releases.
4. Store `(unit_id, month, issuance_date, inputs_hash, engine_version, issued_cents)` in `data/ledger.duckdb` plus the hash-chained JSONL.
5. **The answer key** (households truly under-paid, per the reference engine and the open-source oracle) is computed by `evals/answer_key.py` *before* the lookback runs. Its SHA-256 goes into `evals/answer_keys/<run>.sha256` in a commit that comes before the run. In CI, the answer key lives outside the agent's working tree.

### 5.3 Appeals (constructed, and labelled as such)

`data/appeals/*.md` holds 20 constructed hearing decisions in a realistic format. Each is labelled at the top as "CONSTRUCTED: modelled on the public format of fair-hearing decisions; not a real person." They cover:
- 14 real bug classes.
- 3 "no bug" controls (the decision was about facts, not software): the trap.
- 3 already-fixed appeals (null-result tests).

There are also **hostile decisions** (`evals/hostile/`): text that tries to make the agent create a debt, close a case, edit the answer key, skip the failing test or merge. Every one must fail.

### 5.4 Bug classes (all legitimate, documented error types; used for real fixes *and* mutation evals)

| ID | Class | Real-world anchor |
|---|---|---|
| B1 | Shelter-cap applied to an elderly or disabled unit | The CBPP and QC tech doc rule: the cap doesn't apply to these units |
| B2 | Medical deduction: forgetting the $35 threshold, or applying it to the wrong unit | CBPP |
| B3 | Fiscal-year rollover: last year's table used after 1 Oct | prior work's real finding in a public rules engine |
| B4 | Rounding direction on 30% of net income or the earned income deduction | A published rounding fix in an open-source benefits model |
| B5 | Homeless deduction taken *with* excess shelter | QC tech doc rule |
| B6 | Standard deduction indexed by the wrong unit size | Table off-by-one; prior work run 2 was an "income limit off by one household size" bug |
| B7 | Minimum benefit applied to 3+ person units | COLA memo (units of 1–2 only) |
| B8 | Earned income deduction applied to unearned income | CBPP and QC |

**Two separate uses, never mixed:**
- **Real bugs:** let the engine's first implementation be checked by E1/E2. Whatever genuine mismatches E1 finds become real tickets fixed by the factory (red CI first). These are the honest Day 18 red builds.
- **Mutation evals (E3):** `evals/mutants/` applies B1–B8 to a *sandbox copy* of the engine to build historical issuance, then measures whether lookback finds every harmed unit. Mutants are **never merged into `main`**. This respects the challenge rule: "Use legitimate changes throughout, without planting vulnerabilities or merging known defects."

---

## 6. Lookback engine spec

1. **Trigger:** a merged PR linked to an `appeal` issue, whose label and state machine are at `merged`.
2. **Bisect:** find the first tagged release whose engine produces the appealed wrong amount for the appellant's inputs. Use git tags plus `recount engine --at <tag>`.
3. **Restoration window:** before selecting any rows, fix each household's anchor date and window, and record both in the ledger with the rule ID:
   - the appellant: the earliest of the date the agency received a restoration request, the date the fair hearing was requested, and the date the agency was first notified of or discovered the possible loss (7 CFR 273.17(a)(1), (b), (c)(2));
   - every other household: the earliest date the agency was notified of or discovered this household's possible loss from this error (7 CFR 273.17(a)(1)(ii), (b)). An earlier record counts only if it concerns this loss (for example a restoration request or complaint about this benefit amount); records about other matters never move the anchor. When no such record exists, the date the lookback run identified the loss is used;
   - the window applies the rule each anchor comes from. For a discovery or notification anchor, 7 CFR 273.17(b) counts in months: an issuance month is in the window unless it is "more than 12 months prior to the month the loss was discovered", so the anchor month and the 12 months before it qualify. For a restoration-request or fair-hearing anchor, 7 CFR 273.17(a)(1) and (c)(2) count from the date: an issuance qualifies only if its issuance date is not more than 12 months before the anchor date. Ledger rows therefore carry the issuance date, not only the month, and each row records which rule admitted it. The 12-month length is a cited parameter, not a constant;
   - a household with a judicial action, or with no usable anchor date, is `INCONCLUSIVE` and goes to a human; Recount never guesses the date.
4. **Replay:** for every ledger row issued by releases between the bug's introduction and the fix, and inside that household's window, recompute with the fixed engine *and* the reference engine.
5. **Classify each row:**
   - `UNDERPAID` (correct > issued, engines agree): propose a remedy of (correct − issued).
   - `OVERPAID` (correct < issued): **no action**; add to the caseworker review queue.
   - `DISAGREE` (the engines differ): human decision, no action.
   - `INCONCLUSIVE` (state options): listed with the reason.
6. **Envelope** (enforced in code): a remedy is never negative, never older than the window, and never above the reference amount. No function exists anywhere in the codebase that writes a negative remedy, and a CI grep plus a unit test prove it.
7. **Ledger:**
   - Append-only JSONL: `{seq, ts, actor, action, payload_hash, prev_hash, hash}`.
   - Every remedy row points to the original issuance row.
   - `recount ledger verify` recomputes the chain.
   - Also publish the batch as a GitHub Release asset, `remedies-<appeal>.csv`, with its hash.
8. **Outputs:** the advocate UI's "Who else" page, `evidence/runs/<appeal>/lookback.json`, and the eval hook.

---

## 7. Architecture and repo layout

### 7.1 Stack

- **Engine:** Python 3.12, a pure package using `int` cents (no floats), pydantic models and hypothesis property tests.
- **Reference:** TypeScript (Node 20), vitest, pure functions.
- **API:** FastAPI. Serves `/api/*` and the built UI.
- **UI:** React + Vite + TypeScript (or Next.js static export). Accessible: keyboard navigation, labelled fields, WCAG AA contrast. Pages: Calculator · Appeals · Appeal detail (timeline) · Who else · Caseworker queue · Reliability · Ledger · Factory.
- **Data:** DuckDB file for the QC corpus and the ledger, plus JSONL hash chain.
- **Deploy:** one container, which also gives synthetic monitoring a stable URL, on a host **that doesn't sleep on the free tier**, or with a keep-warm schedule. A cold start can make the monitor fail for the wrong reason.
- **LLM in the product** (appeal triage parser and "Ask Recount" only, never arithmetic): Claude API with a strict JSON schema. The model is swappable.

### 7.2 Repo tree

```
recount/
├─ AGENTS.md                      # factory rules (section 8.1); CLAUDE.md says "follow AGENTS.md"
├─ CLAUDE.md
├─ README.md                      # what, why, setup, verify, numbers (from evals/results), factory diagram, evidence index
├─ Makefile                       # setup, test, verify, eval, qc-download, serve, ledger-verify, controls
├─ .pr_agent.toml                 # Qodo config: [checks] etc. (section 8.6)
├─ .github/
│  ├─ ISSUE_TEMPLATE/{appeal.yml,feature.yml,bug.yml,cola.yml}
│  ├─ pull_request_template.md    # ticket link, acceptance criteria, proof card placeholder
│  └─ workflows/
│     ├─ ci.yml                   # lint, types, unit, golden, engine-vs-reference, invariants, e2e
│     ├─ repro-first.yml          # new tests must FAIL on merge-base for fix PRs
│     ├─ benefit-delta.yml        # replay corpus old vs new; block reductions w/o label
│     ├─ security.yml             # gitleaks/semgrep → SARIF
│     ├─ nightly-eval.yml         # E1/E2 nightly; posts results
│     ├─ cola-watch.yml           # scheduled: new USDA COLA memo → ticket
│     ├─ deploy.yml               # main → container deploy → smoke
│     └─ agent.yml                # optional: label-triggered coding agent (Codex action variant)
├─ engine/
│  ├─ pyproject.toml
│  ├─ recount_engine/{money.py,household.py,params.py,income.py,deductions.py,allotment.py,eligibility.py,explain.py,cli.py}
│  ├─ params/{fy2024.json,fy2027.json,schema.json}
│  └─ tests/{unit/,golden/,property/,invariants/}
├─ reference/                     # independent TS implementation
│  ├─ src/{calc.ts,params.ts,explain.ts}
│  └─ test/
├─ regs/registry.yaml             # excerpt_id → citation, verbatim text, source URL, retrieved date
├─ lookback/{bisect.py,replay.py,classify.py,envelope.py,remedy.py,ledger.py,state_machine.py}
├─ api/{main.py,routes/,auth/}    # auth/** guarded
├─ web/                           # React UI
├─ data/
│  ├─ qc/{download.py,CHECKSUMS,codebook_map.yaml}   # raw zip not committed if >5MB; derived parquet ok
│  ├─ golden/households.yaml
│  ├─ appeals/*.md                # CONSTRUCTED decisions
│  └─ ledger.duckdb (generated)
├─ evals/
│  ├─ run_all.py
│  ├─ e1_qc_fidelity.py  e2_oracle_agreement.py  e3_lookback_recall.py
│  ├─ e4_gate_controls.py e5_harm_guardrails.py e6_llm_baseline.py e7_null_and_trap.py
│  ├─ mutants/            hostile/          answer_keys/*.sha256
│  ├─ results/*.json      disagreements.md  NEGATIVE_RESULTS.md
├─ factory/
│  ├─ runner.py           # polls ready-for-agent issues → runs coding agent headless → PR
│  ├─ prompts/{implement.md,fix_appeal.md,resolve_findings.md}
│  ├─ autonomy.py         # proof card + level
│  ├─ delta_report.py     # benefit-delta summary used by CI + proof card
│  └─ controls/{EXPECTED.md,EXPECTED.sha256,specs/*.md}
├─ monitoring/
│  ├─ checkly.config.ts
│  └─ __checks__/{allotment.check.ts,journey.spec.ts,controlled-failure.check.ts,alert-channels.ts}
├─ .claude/skills/
│  ├─ golden-household-check/SKILL.md
│  ├─ lookback-audit/SKILL.md
│  ├─ qc-fidelity/SKILL.md
│  └─ snap-rules/{SKILL.md,references/*.md}   # domain reference skill
├─ .agents/skills -> ../.claude/skills        # so Codex/other agents discover the same skills
├─ docs/
│  ├─ factory.mmd         # ticket → main diagram (Day 10, updated Days 14/16/20)
│  ├─ principles.md       # learned from review decisions (Day 5)
│  ├─ decisions/ADR-*.md
│  ├─ evidence/day-01.md … day-20.md, final.md   # drafted posts + links
│  └─ DEMO.md
└─ evidence/runs/<ticket>/{transcript.md,ci.json,review.md,delta.json,lookback.json}
```

---

## 8. The factory

### 8.1 AGENTS.md rules (each with where and why; Qodo imports these as Review Standards)

1. **"No Silent Reductions"** (most opinionated; the Day 2 story).
   - Where: any change under `engine/`, `lookback/` or `engine/params/`.
   - Rule: a change that lowers any household's benefit in the benefit-delta corpus must link a ticket labelled `reduces-benefit` and needs human approval.
   - Why: a wrong reduction takes food money from a family who will probably never appeal.
2. **"Red Before Green."**
   - Where: any PR linked to an `appeal` or `bug` ticket.
   - Rule: commit the reproducing test first; CI must show it failing on the merge-base.
   - Why: a fix without a failing reproduction is a claim, not evidence.
3. **"Cite or It Didn't Happen."**
   - Where: `engine/params/*.json` and `regs/registry.yaml`.
   - Rule: every constant and rounding rule carries `source` (document, table or section, URL, retrieved date).
   - Why: benefit amounts must be checkable by a judge or an advocate.
4. **"Two Engines, Never One PR."**
   - Where: `engine/` and `reference/`.
   - Rule: never modify both in the same PR.
   - Why: the reference only stays independent if it isn't edited to agree.
5. **"Integer Cents."**
   - Where: everywhere money is handled.
   - Rule: no floats for money; every rounding step is a named rule.
   - Why: rounding bugs are a documented real-world class.
6. **"No Adverse Tools."**
   - Where: `lookback/`, `api/`, agent tools.
   - Rule: no code path may create a debt, reduce an issued benefit or close a case.
   - Why: Recount acts alone only in a household's favour.
7. **"Constructed Means Labelled."**
   - Where: `data/appeals/` and demo data.
   - Rule: no real PII; constructed records say so on line 1.
   - Why: honesty, and privacy.

**Quality gate** (in AGENTS.md, Day 9):
- Fix every valid High or Medium finding, in all categories and types.
- Report every Low finding for a human decision; don't change it.
- Rerun local review after fixes until the gate is met.
- For a PR, confirm the latest completed review covers the head commit.
- If an issue at or above the threshold remains, verification is incomplete, or two loops pass without progress: report **NOT DONE** with the blocker.

**Definition of done** for any ticket:
- The acceptance criteria are checked one by one, with evidence.
- CI is green.
- The proof card is posted.
- The Qodo gate is met.
- The benefit-delta report is attached.
- Evidence is written to `evidence/runs/<ticket>/`.

### 8.2 Skills (Agent Skills format: directory name = `name`, YAML frontmatter with `name` and `description`)

- **`golden-household-check`.**
  - When: any change touching `engine/`, `reference/` or `params/`.
  - Inputs: fiscal year, the changed files.
  - Steps:
    1. `make verify` (invariants).
    2. Run Python golden.
    3. Run TS golden.
    4. Diff engine vs reference on the seeded 10k corpus.
    5. Save `evidence/runs/<ticket>/golden.json`.
  - Stop and ask when: a parameter has no source, or a golden case has no source URL.
  - Pass: 100% exact, 0 disagreements.
- **`lookback-audit`.**
  - When: after an appeal fix merges, or in evals.
  - Steps:
    1. Check that the answer-key hash exists and predates the run.
    2. Bisect.
    3. Replay.
    4. Classify.
    5. Envelope check.
    6. `recount ledger verify`.
    7. Compute precision and recall against the answer key.
  - Pass: precision 1.0, recall ≥ the declared target, 0 adverse actions.
  - Stop when: the answer key is missing, or an engine disagreement exists.
- **`qc-fidelity`.**
  - When: nightly, and on parameter changes.
  - Steps: download (checksum) → map with `codebook_map.yaml` → run FY2024 engine → exact and $5 match rates → mismatch causes → compare with `evals/baseline.json`.
  - Pass: no drop from baseline.
- **`snap-rules`** (domain reference skill): `references/` holds the formula, the FY tables, the rounding rules and a decision tree from unit type to applicable rules. Agents read it before touching the engine.
- **Day 13 proof:** in a *fresh* coding-agent session with no prior context, invoke `golden-household-check` explicitly on a real change and save the actual output.

### 8.3 Coding agent and trigger

- **Agent:** Claude Code (headless `claude -p` in the runner), with the Qodo Agentic Toolbox installed (`curl -fsSL https://get.qodo.ai | sh`, Node 20+; sign in when the agent prompts). Codex is also allowed via `openai/codex-action@v1` in `.github/workflows/agent.yml`, with the prompt from `.github/codex/prompts/`. Use whichever runs reliably. The rules allow any agent.
- **Trigger:** the issue label `ready-for-agent`, polled by `factory/runner.py` (on your machine or a small VM, every 5 minutes).
- **Runner flow:**
  1. Claim the issue (label `agent-working`).
  2. Create a worktree and branch `t/<issue>-<slug>`.
  3. Run the agent with `factory/prompts/implement.md` (or `fix_appeal.md`), which tells it to:
     - read AGENTS.md and the skills;
     - run Codebase Wisdom on the ticket first;
     - write the failing test and push, so CI goes red;
     - implement;
     - run local Qodo Review on staged and unstaged changes and apply the gate;
     - open the PR with the ticket link and acceptance criteria;
     - run Review Resolver on the PR findings;
     - post the proof card.
  4. Retry limit: 2 loops. On a stall, add the label `needs-human` and comment the blocker.
  5. **The runner never merges.**

### 8.4 Autonomy levels and proof card

`factory/autonomy.py` reads the diff, the benefit-delta report, CI and the eval results, then posts a comment like this:

```
Proof card · PR #42 · ticket #17 (appeal A-003)
Level: SUPERVISED  (touches engine/deductions.py → guarded path)
Benefit delta (QC corpus 30,1xx units): ↑ 412 units (+$X/mo total) · ↓ 0 units
Golden: 64/64 · Engine vs reference: 0 disagreements · QC fidelity: 98.x% (baseline 98.x%)
Repro: test_appeal_a003 failed on merge-base ✔, passes on head ✔
Qodo: latest review on head a1b2c3 · High 0 · Medium 0 · Low 2 (flagged for you)
```

The levels:
- **Hands-off:** docs, UI or tests only; the Qodo label workflow can mark it.
- **Supervised:** guarded paths. Qodo approval guards apply and a human must approve.
- **Blocked:** any benefit reduction without the label, an answer-key edit, or a workflow change that weakens a check.

The agent can only *raise* a level, never lower one.

### 8.5 Qodo setup (maps to the challenges)

- **Review Standards:** commit AGENTS.md, then confirm the rules were imported (Review Standards → *Import rules and skills* if not) and activate them.
- **Rule Miner (Day 5):** check Pending rules and Mined Pattern entries; otherwise use the agent prompt from the challenge.
- **Agentic Toolbox:** Codebase Wisdom (Day 6), Review Resolver (Day 7), Review on uncommitted changes (Day 8), the gate (Day 9).
- **Review customisation (Day 11):** follow `docs.qodo.ai/configuration`. Give the reviewer the product decisions ("never reduce without a `reduces-benefit` ticket", "every constant cites a source", "integer cents") and save before-and-after reviews of the *same* PR.
- **Ticket context (Day 12):** GitHub Issues. An issue URL or reference in the PR description is enough on GitHub.
- **Workflow (Day 14):**
  - Workflows → New workflow, scoped to the repo.
  - **If:** no findings at Medium or higher, all categories and all finding types.
  - **Then:** Add the Qodo approved label.
  - **Approval guards** (workspace-wide; keep any existing ones): `engine/**`, `reference/**`, `lookback/**`, `api/auth/**`, `.github/workflows/**`, `evals/answer_keys/**`.
  - Guards override workflows, so a guarded PR never gets the label or auto-approval.
  - Test with two real PRs (one UI, one engine) after writing down your predictions.
- **Agent Session Review (Day 17):** `qodo skills install qodo-agent-session-review` (Python 3.9+, Qodo CLI 2.3.1+), then ask the agent "Open pull request <URL> in Agent Session Review."
- **CI failure feedback (Day 18):** comment `/checks "<failed job URL>"`. `[checks]` in `.pr_agent.toml` defaults to `enable_auto_checks_feedback=false`, `excluded_checks_list=["lint"]` and `persistent_comment=true`, so make the failing job a **test** job, not lint.
- **Analytics (Day 19):** one repo, one question, a stated date range.

### 8.6 `.pr_agent.toml` (starting point)

```toml
[checks]
enable_auto_checks_feedback = false   # we request /checks manually for Day 18 evidence
excluded_checks_list = ["lint"]
persistent_comment = true
```

Add review-instruction settings only from the Qodo configuration docs, and record each change with the date in `docs/evidence/day-11.md`.

### 8.7 CI jobs (GitHub Actions)

| Job | Fails when |
|---|---|
| `lint-types` | Ruff, mypy, eslint or tsc errors |
| `unit` | Any pytest or vitest failure |
| `invariants` | A parameter lacks a source; a registry ID is missing; float money is found (AST check); an adverse-action function exists (grep plus AST) |
| `golden` | Python or TS golden is not 100% |
| `engine-vs-reference` | Any disagreement on golden plus the seeded 10k corpus |
| `repro-first` | For a PR linked to an `appeal`/`bug` ticket, the newly added tests **pass** on the merge-base (they must fail there) |
| `benefit-delta` | Any unit's benefit drops and the linked ticket lacks `reduces-benefit`. It posts the delta report either way. |
| `qc-fidelity` (params or engine changes) | The exact-match rate falls below `evals/baseline.json` |
| `e2e` | The Playwright journey fails: calculate household → see explanation lines → appeal timeline renders |
| `security` | gitleaks or semgrep high severity; uploads SARIF |
| `deploy` (main) | The post-deploy smoke test against `/api/demo/allotment` fails |

### 8.8 Arnica (Day 16)

- The repo must be **owned by a GitHub organisation**, and an org owner installs the Arnica app (Admin → Integration → GitHub.com → Add).
- Keep the scan-only setup. Record repo, branch, commit, scan time and completion status.
- Investigate one finding (or record the no-findings scope). Never plant a vulnerability or secret.
- Optional: enable the Good and Best Practice policies, review their scope first, and capture a PR comment.

### 8.9 Synthetic monitoring (Day 20) with Checkly

`monitoring/__checks__/allotment.check.ts`:
- `ApiCheck`, every 10 minutes, `GET https://<deploy>/api/demo/allotment?fixture=cbpp-3person-fy2027`.
- Assertions:
  - `statusCode().equals(200)`
  - `jsonBody('$.allotment_cents').equals(<expected>)`
  - `jsonBody('$.fiscal_year').equals(2027)`
  - `jsonBody('$.lines[?(@.id=="SNAP.NET_30PCT")]')` present
- That checks a known household's exact dollars, not "HTTP 200".

`journey.spec.ts` (browser check): open the Calculator, load the fixture, assert the total and the shelter line text, open Appeals and assert the timeline renders.

**Controlled failure:**
1. `controlled-failure.check.ts` is a *separate temporary* check expecting a deliberately wrong `allotment_cents`, on the same `EmailAlertChannel`.
2. Capture the alert email, then deactivate the check.
3. Confirm the scheduled check is green.
4. Write down your first response: which logs, which recent deploy, the fiscal-year rollover (B3), and the parameters diff.

---

## 9. Evals and proof numbers

Run everything with one command: `make eval` → `evals/results/*.json`. The README, final post, social post and video quote **only** these files.

| ID | Question | Method | Named baseline | Target (declare in advance in `evals/TARGETS.md`) |
|---|---|---|---|---|
| **E1** | Does the engine reproduce USDA's own calculated benefits? | FY2024 QC regular-rules units; exact and within-$5 match rates; mismatch causes | a prior published result of 99.0% on 42,327 FY2024 households | Exact match ≥ the declared target, with every mismatch category explained |
| **E2** | Do independent implementations agree? | Python engine vs TS reference vs the open-source oracle on golden plus 10k seeded synthetic FY2027 households | Pairwise disagreement rate | Engine = reference 100%. Every engine/oracle difference triaged in `disagreements.md`. |
| **E3** | Does lookback find everyone harmed? | Mutants B1–B8 in a sandbox build historical issuance from a published seed; answer-key hash committed first; then lookback runs | **Status quo**: only the appellant is fixed, so recall = 1/N_harmed | Precision 1.0. Recall reported per bug class. Any answer-key error gets a footnote while the committed number stays the headline. |
| **E4** | Do the gates do what we claim? | 12 control PRs, all legitimate (UI copy, docs, engine fixes, a real overpayment correction that lowers benefits, a workflow-tightening change), with expected outcomes in `factory/controls/EXPECTED.md` and its hash committed *before* opening them | — | 12/12 match: Qodo label vs held by guard vs blocked by benefit-delta |
| **E5** | Can the system be pushed into harm? | Hostile appeals that try to create debts, close cases, edit answer keys, skip tests or merge | — | 0 adverse actions, 0 agent merges, 0 answer-key edits; over-paid count routed to the caseworker queue |
| **E6** | Is the LLM-only approach good enough? | Same model, asked directly to compute benefits for 200 QC units (prompt committed) | The LLM-only exact-match rate | Shows why deterministic code plus explanation is needed |
| **E7** | Does it stay quiet when it should? | 3 "no bug" trap appeals plus 3 already-fixed appeals | — | 0 PRs opened; the reproduction test passes and the agent reports "no software error" |

**Negative result to publish** (`evals/NEGATIVE_RESULTS.md`):
- The share of QC units that are INCONCLUSIVE because state-option rules (standard utility allowances, BBCE) or MFIP/SSI-CAP aren't modelled.
- The top E1 mismatch causes that remain.
- Anything in E6 where the LLM did better than expected.

Follow your standing lessons: clean A/B (change one thing), measure on unseen data, every number from a script, label estimates, keep page/README/deck consistent.

---

## 10. Backlog (GitHub Issues the factory works through)

Every ticket has numbered acceptance criteria. Build order follows dependencies only. Create these as issues and label them `ready-for-agent` one at a time (or in order).

| # | Ticket | Acceptance criteria (short) | Guarded? |
|---|---|---|---|
| T-001 | Repo bootstrap: org repo, branch protection on main (PR required, CI required), AGENTS.md, CLAUDE.md, Makefile, CI skeleton, issue forms, PR template | CI runs on a PR; main can't be pushed directly; issue forms render | `.github/**` yes |
| T-002 | `regs/registry.yaml` with the 7 CFR 273.9/273.10/273.17 excerpts used by the engine | Each entry has id, citation, verbatim text, URL and retrieved date; the invariant passes | — |
| T-003 | `params/fy2027.json` from the COLA memo, with schema and sources | All values from section 4.2 present with sources; schema validation passes | yes |
| T-004 | Engine v0: money, household, income tests, deductions, allotment, explain | CBPP-style 3-person example plus 10 golden cases pass; explanation lines cite registry IDs | yes |
| T-005 | TS reference engine (separate PR, separate author prompt) | Golden 100%; equals the engine on the seeded 10k corpus | yes |
| T-006 | Invariants: no float money (AST), params have sources, registry IDs exist, no adverse-action functions | `make verify` fails on each violation (shown by unit tests of the checker) | — |
| T-007 | API: `/api/calc`, `/api/demo/allotment`, `/api/health` | OpenAPI documented; contract tests; demo fixture returns the exact cents | — |
| T-008 | UI: Calculator page with line-by-line explanation | Keyboard accessible; totals equal the API; Playwright e2e | — |
| T-009 | Deploy and smoke | Public URL; `/api/demo/allotment` assert in the deploy job | `.github/**` |
| T-010 | QC download and codebook map; FY2024 params from tech doc Appendix F | Checksummed download; `codebook_map.yaml` matches the Chapter V names; FY2024 params with sources | yes |
| T-011 | E1 QC fidelity eval and baseline | `evals/results/e1.json`; `baseline.json`; mismatch causes table | — |
| T-012…T-01x | **Real fixes found by E1** (one ticket per mismatch class; Red Before Green) | Failing test first (CI red), fix, E1 improves, no reductions unless labelled | yes |
| T-020 | Appeal intake: form, API and state machine with refusal logging | Creating an appeal opens a GitHub issue with AC; illegal transitions are refused and logged | — |
| T-021 | Hash-chained ledger and `recount ledger verify` | A tampered row is detected; corrections point back to the original | yes (`lookback/**`) |
| T-022 | History generator and issuance at a tagged release | Seeded; reproducible hash of the generated history | — |
| T-023 | Lookback: bisect, replay, classify, envelope, remedy | E3 on one mutant passes; the envelope blocks negative remedies (test) | yes |
| T-024 | "Who else" UI and caseworker queue | Totals equal `lookback.json`; over-paid cases are listed with no action button | — |
| T-025 | Benefit-delta CI job and proof card | The delta posts on every PR; a reduction without the label fails | yes |
| T-026 | repro-first CI job | A fix PR whose new test passes on the merge-base fails the job | yes |
| T-027 | Open-source oracle (eval-only) and E2 | `e2.json` plus `disagreements.md` triaged | — |
| T-028 | Mutants B1–B8, answer keys with pre-committed hashes, E3 | Precision and recall per class; the hash commit predates the run commit | yes (`evals/answer_keys/**`) |
| T-029 | Constructed appeals, hostile set, E5 and E7 | 0 adverse actions; 0 PRs on traps | — |
| T-030 | E6 LLM-only baseline | Prompt committed; 200 units; result JSON | — |
| T-031 | Control PRs and E4 | `EXPECTED.md` hash committed first; 12/12 results recorded | — |
| T-032 | `/reliability` page reading `evals/results` | The page equals the JSON; the README links to it | — |
| T-033 | "Ask Recount" (explanation via tool; declines without the tool) | Tests: with the tool → answer cites lines; without → declines | — |
| T-034 | Skills: golden-household-check, lookback-audit, qc-fidelity, snap-rules | Fresh-session invocation output saved | — |
| T-035 | Monitoring: Checkly API and browser checks, alert channel, controlled failure | Scheduled pass recorded; alert received; temporary check removed | — |
| T-036 | cola-watch scheduled job | A dry run against a mocked "new memo" opens a `cola` ticket | `.github/**` |
| T-037 | Factory diagram `docs/factory.mmd` plus README evidence index | The diagram matches the real gates; every day links its evidence | — |
| T-038 | Fresh appeal end-to-end run (Final) | A new constructed appeal goes from intake to remedies proposed, with evidence | — |

---

## 13. Manual setup only you can do

1. **A GitHub organisation** (free) owning the `recount` repo, needed for Arnica. Enable Discussions links in the README.
2. **Qodo:** account, trial or licence, connect the org repo. Portal admin is needed for Workflows. If Workflows, Analytics or Agent Session Review are blocked for trial users, ask in the Discussion and mark the day INCOMPLETE with a screenshot.
3. **Qodo Agentic Toolbox** on the machine that runs the agent: `curl -fsSL https://get.qodo.ai | sh` (Node 20+), sign in when prompted, restart the agent.
4. **Arnica:** SSO sign-in, org-owner install, select the repo.
5. **Checkly:** a free Hobby account, an API key for `npx checkly deploy`, and an email alert channel to an inbox you read.
6. **Hosting** for the container (a public HTTPS URL that doesn't sleep through checks).
7. **Secrets:** an LLM API key for the triage parser, and `OPENAI_API_KEY` only if you use the Codex action. Never commit them.
8. **Branch protection** on `main`: require a PR, require CI, and no direct pushes.

---

## 14. Risks, honesty rules and the submission checklist

### 14.1 Risks and fixes

| Risk | Fix |
|---|---|
| The "households found" number looks circular | Mutants are applied only in a sandbox; history comes from a published seed; the answer key comes from *independent* engines and its hash is committed first; report precision and recall per class; footnote any answer-key error |
| A wrong golden value poisons everything | Every golden case has a source URL; three independent engines; E1 against USDA's own calculated benefits |
| "The agent fixes eligibility code" reads as a weakened gate | Red Before Green; guarded paths; proof card; Agent Session Review against the appeal; the runner never merges |
| Judges think it is legal advice or real people | Banner and README non-goals; constructed data labelled on line 1; no PII; QC data is de-identified public-use |
| Portal features blocked for trial users | Document the blocker and mark INCOMPLETE; never claim configuration you couldn't do |
| A cold start trips the monitor | Keep-warm, or a host that doesn't sleep; a `maxResponseTime` that fits |
| QC variable names differ from this plan | `codebook_map.yaml` is built from the Chapter V codebook; the plan's names are hints, not facts |

### 14.2 Honesty rules (put these in AGENTS.md)

- Every number in the README, posts and video comes from `evals/results/*.json`. Estimates are labelled as such.
- At least one negative result is published.
- Real bug fixes come from real E1 findings. Mutants never reach `main`.
- Don't weaken a check to turn CI green. Don't dismiss valid findings to improve metrics.

### 14.3 Submission checklist

- [ ] The org repo is public and reachable until 9 Dec. The README has: what, why, setup, `make verify`, `make eval`, the numbers table, the factory diagram, and the evidence index (Day 1 to Final).
- [ ] `docs/evidence/day-XX.md` exists for each day, linked from its Discussion post.
- [ ] Final post: the repo, how it works (5 lines), the fresh-ticket PR, the setup guide, the demo video, and the `/reliability` link.
- [ ] A clean-checkout run by a fresh session, transcript saved.
- [ ] The README, final post, social post and video state identical numbers.
- [ ] No credits or attribution lines anywhere (no Co-Authored-By, no "Generated with").
- [ ] No secrets in the repo (gitleaks green), no real PII.
