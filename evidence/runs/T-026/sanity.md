# Repro-first on real history

Local runs of `python -m factory.repro_first` with each PR's linked issue labels (`bug`).

## PR #24 (T-012, engine fix)

exit 0

#### Repro first · merge-base `22c770642c` → head `009bd47480`

**PASS**: 1 new test file(s) fail on the merge-base.

| New test file | On the merge-base |
|---|---|
| `engine/tests/test_engine_shelter_rounding.py` | fails (reproduces) |

## PR #26 (T-012b, reference fix)

exit 0

#### Repro first · merge-base `009bd47480` → head `a559e9c713`

**PASS**: 1 new test file(s) fail on the merge-base.

| New test file | On the merge-base |
|---|---|
| `reference/test/shelter.test.ts` | fails (reproduces) |
