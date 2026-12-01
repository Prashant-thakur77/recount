# T-010b red before green

Bug: found by Qodo's local review of T-010. The FY2024 parameter file has no large-household cap (`null`), and the TypeScript reference compared the household size with it. In JavaScript `size > null` is true, so the reference read a cap that does not exist and passed `null` to `BigInt`.

1. Red: commit `20dbbca` adds only `reference/test/fy2024.test.ts`. CI run https://github.com/Prashant-thakur77/recount/actions/runs/46741251773, job `unit` failed: https://github.com/Prashant-thakur77/recount/actions/runs/46741251773/job/142978720595 (`TypeError: Cannot convert null to a BigInt`). The other jobs passed.
2. Green: the next commit checks the cap for `null` explicitly in `reference/src/tables.ts`. Locally 31/31 reference tests pass, including the FY2024 household of 20 ($1,751 + 12 × $219) and FY2027's $3,887 cap.

No file under `engine/` changed (rule 4).
