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

## Qodo PR review of 5e6c2d5

Three findings on the money tracking added above. Failing tests first in `c27bd75`. All fixes are in `tools/verify/invariants.py`.

| Finding | Outcome | Tests |
|---|---|---|
| 623b85a2 Dividing cents by a loop variable passes the gate | Fixed. `for` targets, comprehension targets and `with ... as` targets are money when they are bound from a value that holds cents | `test_float_money_is_reported` (generator, list comprehension, `for` and `with` cases) |
| 85ab127c Cent balances on objects escape the gate | Fixed. An attribute name that is given cents anywhere in the module is money everywhere in it (`self.balance = amount_cents` makes `self.balance / n` a violation) | `test_float_money_is_reported` (the `Ledger` case) |
| c9c23559 Non-money counts fail the division gate | Fixed. Unpacking and constant-index subscripts are matched element by element, against tuple displays and against the positions of a function's return that hold cents. `months, owed = totals(units)` marks only `owed`, and `totals(units)[0]` is not money. A subscript target marks its container, not its index | `test_division_of_values_that_hold_no_cents_passes` (unpacked-count and subscript-target cases) |

Local Qodo review of the fix (base `origin/t/46-invariants`):

| Loop | Result |
|---|---|
| 1 | 2 new (action required): money iterated through `enumerate(...)` was missed, and `[100][0] / n` passed because an indexed element was judged without counting numbers |
| 2 | 1 new, 0 still open, 2 resolved: a dict display holding cents (`{"a": base_cents}.items()`) was not money. The summary also named `map(...)` |

Loop 1 fixes: `enumerate`, `zip`, `sorted`, `reversed`, `list`, `tuple`, `set`, `iter`, `next`, `filter` and `dict` pass cents through, as do `.values()`, `.items()`, `.get()`, `.pop()`, `.copy()` and `.setdefault()` on money. Loop targets over `enumerate`, `zip` and `.items()` are split, so the count and the key are not money. Indexed elements count numbers like any other operand. Loop 2 fixes: dict displays and dict comprehensions whose values hold cents are money, and `map` passes cents through. Tests: four new cases in `test_float_money_is_reported` (`enumerate`, `zip`/`sorted`, `.items()`, `[100][0]`), plus the dict display and `map` cases, and the `enumerate`/`items()` pass case in `test_division_of_values_that_hold_no_cents_passes`. The loop 2 fixes only add reports. They were not reviewed in a third local loop (the limit is two); the PR review covers them.

Up the stack, the new checker was run against `origin/t/74-film` (5da4276), `origin/t/54-appeals-e5-e7` (e87c805), `origin/t/69-factory-hardening` (1ca10f6) and `origin/t/52-ask-recount` (c74adb6). `no-float-money`, `params-sources` and `registry-ids` report nothing on any of them. `t/54` and `t/69` do not yet register these checks, so they were called directly. `t/52` adds `POST /api/ask` to the allowed write routes in its own copy of the checker. The fix merges into that copy cleanly, and `python -m tools.verify` then passes 8/8.

Local: `make lint` clean, all pytest tests pass, `make verify` 8/8 on the real tree.

## Qodo PR review of e3d2efb

Two findings on the money tracking. Failing tests first in `a7a849c`. Both fixes are in `tools/verify/invariants.py`.

| Finding | Outcome | Tests |
|---|---|---|
| b3f6f243 Comprehensions flag unrelated divisions | Fixed. Each comprehension is its own scope, as in Python 3, so `[count for count in amounts_cents]` no longer makes the function's own `count` money. A `:=` inside a comprehension still binds in the enclosing function, and a comprehension evaluated from outside sees its own targets | `test_division_of_values_that_hold_no_cents_passes` (comprehension target case); `test_float_money_is_reported` (`:=` escaping a comprehension) |
| d8c8d53f Money in dictionary keys escapes checks | Fixed. Dict displays and dict comprehensions are money when their keys hold cents, not only their values | `test_float_money_is_reported` (dict comprehension and dict display key cases) |

Local Qodo review of the fix (one loop, base `origin/t/46-invariants`): 0 new, 0 still open. Clean, and it named no further edge cases.

Up the stack, the checker as changed since `5e6c2d5` was applied as a patch to `origin/t/74-film` (5da4276) and `origin/t/52-ask-recount` (c74adb6). It applied cleanly to both, and `python -m tools.verify` passes 8/8 on each. On t/52 that includes its own `POST /api/ask` allowance.

**Known limits.** The money-division check is a static heuristic over names and data flow within one file. It cannot see every way cents reach a division: values passed in from other modules, dynamic attribute access (`getattr`, `setattr`, `__dict__`), `eval`-like constructs, and containers whose cents sit only in keys and are then read through `.items()` (the key from `.items()` is treated as not money, so that ordinary keys can be divided). It may also over-report, for example because an attribute name given cents counts as money everywhere in its module. Integer-cents correctness does not rest on this check alone. The engine's own types (integer cents and `Exact` fractions), the golden cases and the engine-vs-reference comparison also enforce it.

Local: `make lint` clean, all pytest tests pass, `make verify` 8/8 on the real tree.

## Qodo PR review of 478d739 (1 finding, recorded as a known limit)

| Finding | Level | Outcome |
|---|---|---|
| Default-argument money division goes unseen: a `:=` inside a comprehension inside a function's default argument (`def f(seed=[(last := amount_cents) for _ in [0]])`) binds `last` at module level, but the check tracks it in the function's scope, so a later module-level `last / n` is not reported | remediation recommended | Valid, and left unfixed on purpose as one more case under "Known limits" above. This is the fifth round of edge cases in a heuristic checker; each round closed real gaps, but the remaining ones need constructs no code in this repository uses. Integer cents are also held by the engine's own types and by the golden and engine-vs-reference tests. Left for the maintainer to decide whether to keep refining the checker or replace it with a type-based check. |
