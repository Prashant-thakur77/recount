# T-006 local Qodo review (quality gate)

Ticket: https://github.com/Prashant-thakur77/recount/issues/46

| Loop | Result |
|---|---|
| 1 | 6 new (2 action required, 4 recommended) |
| 2 | 2 new, 0 still open, 6 resolved |
| 3 | 0 new, 0 still open, 2 resolved: clean |

| Finding (loop 1) | Fix |
|---|---|
| Marked floats skip the money check | The `# not money:` exemption is removed; the check has no exemptions. `lookback/history.py` now compares the draw with an exact `Fraction(3, 5)` instead of the float `0.6`. The draws are multiples of 2**-53, so the two differ only for the single draw equal to `float(0.6)`. Recomputing the full history with seed 20240930 gives the published hash `683edba2fb6862fe162b565f47b0cb334d1003e0c19126627da2ddf46a1713f7` unchanged |
| External files can pass source checks | A source path must be relative, contain no `..`, not be a symlink, and resolve to a regular file inside the repo (tests for an absolute path, `..` and a symlink) |
| Malformed parameters crash verification | Null or non-record sources and regulatory values are reported as violations (test) |
| Altered regulatory quotes pass verification | Quotes are compared exactly, with no whitespace folding; every current quote matches exactly (test with doubled spacing) |
| Invalid registry references can pass | Every string literal in the engine that starts with `REG-` must equal a registry id exactly (test with a trailing `-`) |
| Other write-route forms evade the check | `api_route`, `add_api_route`, `add_route` and `route` with `methods=` are checked too; methods computed at run time are reported as `UNKNOWN` (tests) |

| Finding (loop 2) | Fix |
|---|---|
| Noun-form adverse names slip past the no-adverse-tools check | An adverse object followed by an action noun is matched too: `benefit_reduction`, `CaseClosure`, `household_termination`, `claim_denial` (tests) |
| Cent totals can be divided as floats | Money detection is recursive (sums, `*_cents` subscripts, `int`/`sum`/`abs`/`min`/`max` of money). In the engine every `/` must be a path join, recognised by its left side (`Path(...)`, a `*_dir`/`*_path` name, `.parent`), so any other division fails whatever its operands are called (tests) |

Local: all pytest tests pass, `python -m tools.verify` 8/8 on the real tree, ruff and mypy clean.
