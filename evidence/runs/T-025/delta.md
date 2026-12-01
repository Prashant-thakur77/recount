# Benefit delta for this PR (local run in a clone at the base commit, as CI runs it)

### Benefit delta · base `a559e9c713` → head `73099c1736`

**PASS**: no household gets less.

| Corpus | Units | Up | Down | Unchanged | Undetermined | Change per month |
|---|--:|--:|--:|--:|--:|--:|
| QC FY2024 (E1 units) | 44,281 | 0 | 0 | 44,281 | 0 | $0.00 |
| Golden households | 18 | 0 | 0 | 18 | 0 | $0.00 |
| Seeded FY2027 | 10,120 | 0 | 0 | 10,120 | 0 | $0.00 |
| **All** | 54,419 | 0 | 0 | 54,419 | 0 | $0.00 |

Golden (head engine vs hand-worked values): 18/18

Engine errors: base 0, head 0. Undetermined: the engine could not settle the amount on one side (INCONCLUSIVE) and nobody lost a determined allotment. A household that loses a determined allotment counts as a decrease of the whole amount.
