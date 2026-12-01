# T-011 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/21

| Loop | Result |
|---|---|
| 1 | 2 new |
| 2 | clean, 2 resolved |

| Finding | Fix |
|---|---|
| Target declaration date is later than today's date | The reviewer works in UTC: the declaration commit was 2026-12-02 02:16 IST, which is 2026-12-01 20:46 UTC. TARGETS.md now states both, and names the commit; that commit was pushed before the eval code existed |
| Mismatch causes are assigned by heuristic, so they may hide engine bugs | Each cause is named only after its mechanism is checked on the row; anything else is reported as `unexplained: <step>` (test). All 3,666 mismatches pass a mechanism check |

## Order of events (the evidence that targets came first)

1. `Declare the E1 targets before the first run`: committed and pushed to `t/21-e1-qc-fidelity` before `evals/e1_qc_fidelity.py` existed.
2. E1 code and its first results come in the next commit.

## Result

`evals/results/e1.json`: 44,275 units compared, exact match 91.72% (target 95%: missed), within $5 99.99% (target 98%: met). The largest cause, 2,288 units, is a real engine bug fixed in T-012.
