# Replay of PR #24 (T-012): merge-base 22c7706 to head 009bd47

Produced locally with `python -m factory.delta_report --base 22c7706 --head origin/t/23-shelter-single-rounding`. Reversing base and head gives 2,656 decreases and exit code 1.

### Benefit delta · base `22c770642c` → head `009bd47480`

**PASS**: no household gets less.

| Corpus | Units | Up | Down | Unchanged | Undetermined | Change per month |
|---|--:|--:|--:|--:|--:|--:|
| QC FY2024 (E1 units) | 44,281 | 2,554 | 0 | 41,727 | 0 | +$2,554.00 |
| Golden households | 18 | 0 | 0 | 18 | 0 | $0.00 |
| Seeded FY2027 | 10,120 | 102 | 0 | 10,018 | 0 | +$102.00 |
| **All** | 54,419 | 2,656 | 0 | 51,763 | 0 | +$2,656.00 |

Largest increases: `qc:10000` +$1.00, `qc:10008` +$1.00, `qc:10027` +$1.00, `qc:10031` +$1.00, `qc:10034` +$1.00

Golden (head engine vs hand-worked values): 18/18

Engine errors: base 0, head 0. Undetermined: the engine could not settle the amount on one side (INCONCLUSIVE) and nobody lost a determined allotment. A household that loses a determined allotment counts as a decrease of the whole amount.
