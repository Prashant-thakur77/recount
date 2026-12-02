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

## Qodo PR review of 94e8c1c

Five open findings on PR #47, none assessed in an earlier loop. Failing tests first in `0b59ff1`, all in `tests/tools/test_verify_invariants.py`; every fix is in `tools/verify/invariants.py`.

| Finding | Outcome | Tests |
|---|---|---|
| 275a634f Invalid rates pass and change benefits (action required) | Fixed. Each regulatory value must be a non-negative integer: `true`, `"20"`, `null`, a list, a negative number or a missing `value` is reported. The keys must equal the fields of the engine's `Regulatory`, so a missing or unknown entry is reported instead of failing when the engine loads | `test_a_regulatory_value_that_is_not_a_whole_number_is_reported`, `test_a_regulatory_record_without_a_value_is_reported`, `test_a_missing_or_unknown_regulatory_value_is_reported` |
| 134ced3b Divided remedy totals escape the gate | Fixed. Money is followed through generator expressions and comprehensions, conditional expressions, tuples, `*_cents` calls, names assigned a value that holds cents and functions that return one, per function scope, until nothing new is found. `sum(u["remedy_cents"] for u in units) / n`, `totals(units)[1] / n` and `months, owed = totals(units); owed / n` are reported. `*_CENTS` names count as money too | `test_float_money_is_reported` (three new cases) |
| 41f7ffb6 Invalid source identifiers crash the gate | Fixed. A `source_id` that is not a string is reported, not raised | `test_a_source_id_that_is_not_a_string_is_reported_not_raised` |
| 5f7a3f5f A malformed source path crashes the gate | Fixed. A path with an embedded NUL is reported as not a file in the repo | `test_a_source_path_with_a_nul_is_reported_not_raised` |
| 7fb23647 Engine money division can pass the gate | Fixed. In the engine a `/` is reported when either operand is money, even if its left side looks like a path, and path names match whole words only (`root_cents`, `profile_total` are not paths) | `test_float_money_is_reported` (two new cases) |

Local Qodo review of the fix (base `origin/t/46-invariants`):

| Loop | Result |
|---|---|
| 1 | 3 new, all over-reporting in the new money tracking: arithmetic with a number made a name money, one function's money names leaked into another, nested returns counted for the outer function |
| 2 | 0 new, 0 still open, 3 resolved: clean |

Loop 1 fixes: a name or function becomes money only from a value that holds cents (a number alone does not count), names are tracked per function scope, and only a function's own returns count. A division the scope walk does not reach (a default argument, a decorator) is judged by the module's money, so nothing goes unchecked. Tests: `test_division_of_values_that_hold_no_cents_passes`, `test_money_in_a_default_argument_is_reported`.

Loop 2's summary named two narrow over-reporting paths without raising them as findings: a subscript assignment target (`rows[i] = a_cents` marks `i` as money) and function names shared across classes. Both fail closed and are left as they are.

Local: `make lint` clean, all pytest tests pass, `make verify` 8/8 on the real tree.
