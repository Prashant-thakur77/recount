
## PR review round 2 (Qodo)

| Finding | Outcome |
|---|---|
| Reference unit tests fail on the golden case (`data/golden/households.yaml`) | Expected on this pull request; no change. G04's corrected expectation (net income 87400) comes from the engine fix, and the TypeScript reference still rounds half of adjusted income first (87500), so `reference/test/golden.test.ts` fails here (1 of 31), as do `engine-vs-reference` and the small-corpus comparison. That is the red state the two-engine gate is meant to show. AGENTS.md rule 4 keeps the reference fix out of this PR: it is PR #26 (`t/25-reference-shelter-rounding`, stacked on this branch), where the reference tests (32 of 32) and `make compare` pass. |
| Shelter property test skips the engine (`engine/tests/test_engine_shelter_rounding.py`) | Valid; fixed. New hypothesis property `test_the_engine_rounds_once_and_never_pays_less_than_rounding_twice` (500 households, FY2024 and FY2027, four areas, with and without an elderly member) runs `calculate()` and checks that the engine's `SNAP.SHELTER_DED` is the single rounding of costs minus the exact half of the engine's own adjusted income, capped where the rules cap it. It runs `calculate()` again with the pre-fix double rounding put back into `recount_engine.deductions`, and checks that neither the deduction nor the allotment is ever lower than that result, with the same status. With the engine's fix reverted by hand, the property fails. The earlier arithmetic check is kept. |

`make lint` and `make verify` clean; `make test` has only the expected engine/reference disagreements above. E1 re-run with `--baseline`: unchanged (exact 0.963704).
