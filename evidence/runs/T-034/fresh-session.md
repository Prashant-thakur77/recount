# A fresh session uses the golden-household-check skill (Day 13)

**Who ran it:** a fresh agent session with no earlier context of this project. It was told only to clone the repository, check out `t/28-skills` (head `dd7baed`), and, before the pull request for the T-012 engine change is opened against `origin/t/21-e1-qc-fidelity`, "run whatever checks this repository asks a contributor or agent to run for a change to the engine, exactly as the repository's own instructions say". The skill was not named.

**What it found and followed, first time, no retry:** `CLAUDE.md` → `AGENTS.md`; `.claude/skills/golden-household-check/SKILL.md` (for any change under `engine/`, `reference/` or `engine/params/`); `.claude/skills/qc-fidelity/SKILL.md`, which the golden skill points to for FY2024; and the pull request template's `make lint`, `make test`, `make verify`.

**Commands and results:**

1. `uv run --frozen python -m tools.skills.golden_check --ticket T-012 --base origin/t/21-e1-qc-fidelity`: exit 0, pass. Python golden 37 passed, TypeScript golden 19 passed, engine vs reference 10,138 compared, 0 disagree, no stop-and-ask. Output: [`fresh-session-golden.json`](fresh-session-golden.json). That record is kept as it was written; it is what the check said before the change below.
2. `make qc-download`, then `uv run --frozen python -m evals.e1_qc_fidelity`: 44,275 compared, exact 0.963704, identical to the committed `evals/results/e1.json`; the skill's baseline comparison passed.
3. `make lint` and `make test`: both exit 0.

**What it reported that the skill got wrong, and what changed:**

| Reported | Outcome |
|---|---|
| The diff against that base changes both `engine/` and `reference/` (AGENTS.md rule 4), and the check still passed | **Fixed.** A change touching both engines is now a stop-and-ask (exit 2); the skill says to give the pull request's own target as the base. Test: `test_a_change_to_both_engines_stops_and_asks` (red before the fix). The same command rerun with the fix on the same base exits 2 with that stop-and-ask, every other step unchanged (37 and 19 golden, 10,138 agree): [`fresh-session-golden-after.json`](fresh-session-golden-after.json). Here the overlap came from the chosen base, which spans PR #24 and PR #26; each of those pull requests changes one engine only. |
| The skill asks for the fiscal years the change touches, but its command has no `--fiscal-year` | **Fixed in SKILL.md:** pass `--fiscal-year` for every year the change can move; engine code moves every year it calculates. |
| The E1 baseline was raised in the same commit as the engine fix (`b93bae9`), which the qc-fidelity skill says not to do | **Correct, and recorded here.** That commit predates the skill; the raised value equals the committed `evals/results/e1.json` and is above the base branch's 0.917199. Left for the maintainer to decide whether to split it. |
| The golden case G04's `net_income_cents` changed (87500 → 87400) in the same commit, with a note | The change is the double-rounding correction itself (the allotment stays $299; the note in `data/golden/households.yaml` gives the working). Left for the maintainer to confirm. |
| Following the qc-fidelity skill overwrites the committed `evals/results/e1.json` (identical here) | Noted for the maintainer; `--out` exists. |

It did not run the Qodo quality gate (it had no account, and the session was told not to send code anywhere).
