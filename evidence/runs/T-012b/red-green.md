# T-012b red before green (paired with T-012)

1. **Red:** the first commit adds only `reference/test/shelter.test.ts`. CI run https://github.com/Prashant-thakur77/recount/actions/runs/46743539931: `unit` failed (https://github.com/Prashant-thakur77/recount/actions/runs/46743539931/job/142986894607), and `engine-vs-reference` failed (https://github.com/Prashant-thakur77/recount/actions/runs/46743539931/job/142986894819) because the engine already rounds once (T-012) and the reference did not. `e2e` also failed in that run, but on the runner's apt install of Playwright's system packages (exit code 100), before any test ran.
2. **Green:** the fix commit makes the reference compute costs minus the exact half of income and round once. Locally: reference 32/32 tests, and engine vs reference agree on all 10,138 households (`make compare`).

No file under `engine/` changed (rule 4).
