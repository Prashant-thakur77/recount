# E2 disagreements: engine and reference vs the open-source oracle

Every number here is copied from `evals/results/e2.json`, produced by `make e2` (ticket T-027). Rerunning `make e2` with the same Python and oracle versions (both recorded in the file) regenerates it byte for byte: the corpus is seeded and its SHA-256 is recorded too.

- **Oracle:** `policyengine-us` 2.157.1 (on `policyengine-core` 3.39.0), installed only in the `oracle` dependency group. Nothing under `engine/`, `api/` or `lookback/` imports it (a test checks).
- **Month simulated:** January 2027 (FY2027). **States:** the 48 States and D.C. are simulated as Florida, whose options in the oracle match Recount's federal defaults (checked on every run: no standard medical deduction, child support as a deduction, no mandatory standard utility allowance, homeless deduction available, no State formula). Alaska, Hawaii, Guam and the Virgin Islands are simulated as themselves, with the SNAP region (including the Alaska tier) set from Recount's area.
- **Agreement test:** for the oracle pairs, the same status (ELIGIBLE or INELIGIBLE) and the same monthly allotment, to the cent. Engine = reference is held to the stricter test the CI comparison uses: status, allotment and net income.
- **Mapping assumptions:** listed in full in `e2.json` under `assumptions`.

These disagreements go to a human. None of them was fixed in this ticket.

## Headline

| Population | Pair | Compared | Agree | Agreement | Not compared (INCONCLUSIVE) |
|---|---|---|---|---|---|
| Golden (18) | engine = reference | 18 | 18 | 100% | 0 |
| Golden (18) | engine vs oracle | 16 | 15 | 93.75% | 2 |
| Golden (18) | reference vs oracle | 16 | 15 | 93.75% | 2 |
| Corpus (10,000 seeded + 120 boundary) | engine = reference | 10,120 | 10,120 | 100% | 0 |
| Corpus | engine vs oracle | 7,715 | 7,350 | 95.269% | 2,405 |
| Corpus | reference vs oracle | 7,715 | 7,350 | 95.269% | 2,405 |

- The E2 target (engine = reference, 100%) is **met** on golden and on the corpus.
- The reference disagrees with the oracle on exactly the same rows as the engine (`reference_oracle_disagrees_on_the_same_rows: true` for both populations), so the triage below covers both pairs.
- 2,405 corpus households (and golden G09 and G18) are INCONCLUSIVE in the engine and are not given to the oracle: the oracle would have to guess the State option or unknown fact the engine refuses to guess. Their reasons are counted in `e2.json` under `engine_inconclusive_reasons`.

## The oracle holds the same FY2027 values

`parameters` in `e2.json` compares 193 FY2027 values the oracle reads on 1 January 2027 with Recount's values from the USDA FY2027 COLA memo: maximum allotments for every area at sizes 1 to 9, 17, 18 and 22 (including the 18-and-over cap), minimum benefits, standard deductions, shelter caps, the homeless shelter deduction, asset limits, the $35 medical threshold, the 20%, 50% and 30% rates, and the gross and net income limits for sizes 1 to 10 (read through the oracle's own income-standard function, which derives them from the poverty guidelines). **0 differ.** No disagreement below comes from a parameter value, and no older-year or projected value had to be substituted.

## How a class is assigned

A class is named only when its mechanism reproduces the oracle's result on that row. `evals/e2_oracle.py` re-derives each household with exact integer and fraction arithmetic under two switches:

- **rounding:** `each_step` (the engine: whole dollars at each income and deduction step), `once` (exact cents to net income, rounded once), or `cents_then_dollar` (the oracle: net income rounded to the cent, then to the dollar);
- **homeless:** `flag` (the engine: the flag replaces the shelter deduction) or `oracle` (the oracle: the homeless deduction only when the unit has shelter costs and it beats the excess shelter deduction).

The engine's configuration reproduces the engine, and the oracle's configuration reproduces the oracle, on **7,731 of 7,731** compared rows (`rederivation_check`). Reproduces means the same status, the same allotment and, for an eligible household, the same net income, so a mechanism that lands on the right allotment through different arithmetic is not accepted. For a disagreement, the class is the single switch that, changed from the engine's setting, reproduces the oracle exactly; if only both switches together do, the row gets the combined class. Any other row would be reported as `unexplained: <first differing step>`. **No row is unexplained.**

## The classes

| Class | Rows | Golden | Status differs | Oracle higher | Engine higher | Oracle minus engine, total | Largest difference | Label |
|---|---|---|---|---|---|---|---|---|
| `rounding granularity: engine rounds each step, oracle rounds once at net income` | 224 | 0 | 0 | 96 | 128 | -$32.00 | $1.00 | modelling difference |
| `homeless deduction: oracle takes the higher excess shelter deduction` | 77 | 0 | 3 | 77 | 0 | +$15,862.00 | $701.00 | modelling difference, candidate engine ticket |
| `homeless deduction: oracle requires shelter costs (none entered)` | 38 | 1 (G06) | 0 | 0 | 38 | -$2,339.00 | $62.00 | modelling difference |
| `homeless deduction and rounding granularity together` | 23 | 0 | 0 | 21 | 2 | +$5,689.00 | $637.00 | modelling difference (both of the above) |
| `oracle rounds sub-cent net income to the cent before the dollar` | 4 | 0 | 0 | 0 | 4 | -$4.00 | $1.00 | modelling difference |

366 rows in all: the 365 corpus disagreements and golden G06. Up to five examples per class, with every engine explanation line (and its registry excerpt ID), every oracle variable and every re-derivation, are in `e2.json` under `engine_oracle_classes.<class>.examples`.

### 1. `rounding granularity: engine rounds each step, oracle rounds once at net income`: modelling difference

**Mechanism.** The engine rounds each income and deduction calculation to the whole dollar under 7 CFR 273.10(e)(1)(ii)(A) (`REG-273.10-e-1-ii-A`: "Round down each income and allotment calculation that ends in 1 through 49 cents and round up each calculation that ends in 50 through 99 cents"). The oracle carries cents (and fractions of a cent) through every deduction and rounds only net income (`snap_net_income`). The difference in net income is at most $1, which moves 30% of net income across a dollar on these rows.

**Example H00048** (Alaska Rural 1, 7 people, 1 elderly member, categorically eligible; earned $3,967.00, unearned $1,443.03, medical $1,343.09, shelter $2,339.00):

| Step | Engine line (registry excerpt) | Engine | Oracle variable | Oracle |
|---|---|---|---|---|
| Gross income | `SNAP.GROSS_INCOME` (REG-273.10-e-1-i-A) | $5,410 ($1,443.03 rounded to $1,443) | `snap_gross_income` | $5,410.03 |
| Earned income deduction | `SNAP.EARNED_DED` (REG-273.9-d-2) | $793 (20% = $793.40, rounded) | `snap_earned_income_deduction` | $793.40 |
| Standard deduction | `SNAP.STD_DED` (REG-273.9-d-1) | $385 | `snap_standard_deduction` | $385 |
| Medical deduction | `SNAP.MEDICAL_DED` (REG-273.9-d-3) | $1,308 ($1,308.09 rounded) | `snap_excess_medical_expense_deduction` | $1,308.09 |
| Income before shelter | `SNAP.ADJUSTED_INCOME` (REG-273.10-e-1-i-H) | $2,924 | `snap_net_income_pre_shelter` | $2,923.54 |
| Shelter deduction (no cap: elderly member) | `SNAP.SHELTER_DED` (REG-273.9-d-6-ii) | $877 ($2,339 - $1,462) | `snap_excess_shelter_expense_deduction` | $877.23 ($2,339 - $1,461.77) |
| Net income | `SNAP.NET_INCOME` (REG-273.10-e-1-i-I) | $2,047 | `snap_net_income` | $2,046 ($2,046.31 rounded) |
| 30% of net income, rounded up | `SNAP.NET_30PCT` (REG-273.10-e-2-ii-A) | $615 ($614.10) | `snap_expected_contribution` | $614 ($613.80) |
| Allotment ($2,632 maximum) | | **$2,017** | `snap_if_takes_up` | **$2,018** |

Re-derivation: `once/flag` gives $2,018, the oracle's amount; nothing else changes.

**Why this label.** Both are readings of the same paragraph: the engine applies "each ... calculation" to every step; the oracle applies it once. The engine's reading is the one its registry excerpt states, and USDA's own QC file records its income and deduction fields in whole dollars (E1's loader refuses any other value and reads the whole file). The direction is mixed (the engine is higher on 128 rows, the oracle on 96) and never more than $1. Not an engine bug; a human may still decide which reading Recount should publish.

### 2. `homeless deduction: oracle takes the higher excess shelter deduction`: modelling difference, candidate engine ticket

**Mechanism.** With `homeless_shelter_deduction: true` the engine subtracts the $205.66 homeless shelter deduction and never looks at shelter costs (`SNAP.HOMELESS_DED`, REG-273.9-d-6-i; deductions.py: "None with the homeless shelter deduction"). The oracle (`snap_excess_shelter_expense_deduction`) grants the homeless deduction only when the unit has housing costs and the homeless deduction is larger than the excess shelter deduction; otherwise it computes the excess shelter deduction from the costs. On all 77 rows the excess shelter deduction is larger, so the oracle pays more.

**Example H00086** (Hawaii, 20 people, 1 elderly member, categorically eligible, homeless; earned $3,835, dependent care $60, shelter costs $3,530.38):

| Step | Engine | Oracle |
|---|---|---|
| Income after earned (20%), standard ($354) and dependent care deductions | $2,654 | $2,654.00 (`snap_net_income_pre_shelter`) |
| Shelter or homeless deduction | homeless $205.66 (`SNAP.HOMELESS_DED`); costs not used | excess shelter $3,530.38 - $1,327.00 = $2,203.38, no cap (elderly member) |
| Net income | $2,448 ($2,448.34 rounded) | $451 ($450.62 rounded) |
| 30% of net income, rounded up | $735 | $136 |
| Allotment ($6,289 maximum) | **$5,554** | **$6,153** |

Re-derivation: `each_step/oracle` gives $6,153, the oracle's amount.

**Example H06040** (eligibility changes; Hawaii, 2 people, not categorically eligible, homeless; unearned $2,647.11, shelter costs $2,184.43): the engine's net income is $2,135 ($2,647 - $306 - $205.66, rounded), over the $2,075 net limit, so the engine says **INELIGIBLE**. The oracle deducts excess shelter of $1,013.875 ($2,184.43 minus half of $2,341.11, under the $1,036 cap), so net income is $1,327 ($1,327.235) and the oracle says **ELIGIBLE, $511**. Re-derivation `each_step/oracle` gives ELIGIBLE, $511.

**Why this label.** 7 CFR 273.9(d)(6)(i) (`REG-273.9-d-6-i`) says "A household receiving the homeless shelter deduction cannot have its shelter expenses considered under paragraphs (d)(6)(ii) or (d)(6)(iii)", and also "a homeless household may choose to claim actual costs under paragraph (d)(6)(ii) of this section instead of the homeless shelter deduction if actual costs are higher and verified". The engine's flag means "this household receives the homeless deduction", which it applies correctly. The oracle models the household's choice. So this is a difference in what the input means, not an arithmetic error in either.

**But it can under-pay, so it is a candidate engine ticket** (see below): when a user sets the flag and also enters shelter costs, the engine silently ignores the costs, even when claiming them would give the household more (on 3 rows here, eligibility itself).

### 3. `homeless deduction: oracle requires shelter costs (none entered)`: modelling difference

**Mechanism.** The oracle grants the homeless shelter deduction only when the unit's housing cost is above zero. These 38 households have the flag set and no shelter costs, so the oracle grants no shelter deduction at all, while the engine grants $205.66.

**Example G06** (golden: one person, earned $800, homeless, no shelter costs entered):

| Step | Engine | Oracle |
|---|---|---|
| Earned deduction, standard deduction | $160, $217 | $160, $217 |
| Homeless deduction | $205.66 (`SNAP.HOMELESS_DED`, REG-273.9-d-6-i) | none (`snap_excess_shelter_expense_deduction` = $0: housing cost is $0) |
| Net income | $217 ($217.34 rounded) | $423 |
| 30% of net income, rounded up | $66 | $127 |
| Allotment ($306 maximum) | **$240** (the golden answer, worked by hand) | **$179** |

Re-derivation: `each_step/oracle` gives $179.

**Why this label.** The regulation grants the deduction to households "in which all members are homeless individuals but are not receiving free shelter throughout the month", and lets the State make a household "with extremely low shelter costs ineligible". The oracle infers eligibility from a cost above zero; Recount takes the flag as the State's determination that the household qualifies (a homeless household's costs are often not rent). Neither is an arithmetic bug. The engine is higher on all 38 rows, by at most $62.

### 4. `homeless deduction and rounding granularity together`: modelling difference

**Mechanism.** A homeless class (2 or 3) and class 1 on the same row: neither switch alone reproduces the oracle, both together do. 21 of the 23 rows have shelter costs (class 2 plus rounding, the oracle higher); the other 2 have none (class 3 plus rounding, the engine higher). `rows_with_shelter_costs` in `e2.json` gives the split.

**Example H01031** (48 States and D.C., 22 people, 1 elderly member, homeless; earned $954.00, unearned $1,713.37, shelter costs $2,648.79; 30% option "round the allotment down"):

| Re-derivation | Allotment |
|---|---|
| engine (`each_step/flag`) | $3,298 (the engine's amount) |
| homeless rule only (`each_step/oracle`) | $3,706 |
| rounding only (`once/flag`) | $3,298 |
| both (`once/oracle`) | **$3,705**, the oracle's amount |

The oracle's excess shelter deduction is $1,564.51 ($2,648.79 - half of $2,168.57, no cap), so its net income is $604; with whole-dollar steps it would be $1,565 and $603. The homeless rule alone lands $1 away; only both switches reproduce the oracle's $604 net income and $3,705 allotment.

**Why this label.** Each part is a modelling difference (classes 1, 2 and 3), and the candidate ticket for class 2 covers the 21 rows with shelter costs.

### 5. `oracle rounds sub-cent net income to the cent before the dollar`: modelling difference

**Mechanism.** The oracle's intermediate amounts can hold fractions of a cent (20% of $2,309.37 is $461.874). `snap_net_income` rounds net income to the cent first and then to the dollar, so an exact net income of $233.496 becomes $233.50 and then $234. Rounding the exact amount once gives $233, and so does the engine's whole-dollar rounding at each step.

**Example H01041** (Alaska Urban, 20 people, earned $2,309.37, shelter costs $2,317, capped at $1,229):

| | Engine | Exact, rounded once (`once/flag`) | Oracle |
|---|---|---|---|
| Income before shelter | $1,462 | $1,462.496 | $1,462.496 (`snap_net_income_pre_shelter`, reported to the cent as $1,462.50) |
| Net income | $233 | $233 ($233.496) | $234 |
| Allotment ($4,965 maximum, allotment rounded down) | **$4,895** | $4,895 | **$4,894** |

**Why this label.** The oracle's source states that rounding to cents first is deliberate ("273.10(e)(1)(ii)(A) states the rule in whole cents"), and a case file computed in cents would carry $461.87, not $461.874, and reach $233.50 too. Under the engine's own rule no fraction of a cent ever arises. This is a choice about sub-cent precision, not a bug on either side. 4 rows, $1 each, the engine higher.

## Mapping decisions checked on rows (not disagreement classes)

- **Medicare Part B premiums.** In the first full run, the oracle's medical deduction exceeded Recount's medical costs for units with members aged 65 or over. Reading the oracle's formulas showed why: `medical_expense_health_insurance_premiums` adds a modelled Medicare Part B premium for every member taken to be enrolled in Medicare. Recount's `medical_expenses_cents` is the household's whole out-of-pocket medical cost, so the mapping now sets premiums to 0. `medicare_premium_sensitivity` measures the effect: with the imputation left on, the oracle's result would change on **180** of the 3,185 compared rows with an elderly or disabled member, with the medical deduction up to **$419.00** higher.
- **Utility allowance.** The oracle granted a utility allowance on **0** rows (`rows_with_oracle_utility_allowance`), as intended: shelter costs map to rent, and Recount's "actual" utility costs are already inside them.
- **State options.** `state_checks` confirms Florida, Alaska, Hawaii, Guam and the Virgin Islands all match the federal defaults listed above. Each value is read from the oracle: the deduction options from its parameters, and "no State formula" by running its formulas on probe households in that State (`state_formula`: no State SNAP variable of that State runs, the minimum allotment equals the federal one, and no State add-on or emergency allotment is paid).
- **Unmappable households.** Every household the engine settles could be mapped (`unmappable` is empty).

## Engine bugs, oracle bugs and candidate tickets

- **Engine arithmetic bugs found: none.** Every disagreement has a mechanism that reproduces the oracle's result exactly, and the engine computes what its inputs say on every row.
- **But one engine behaviour can under-pay, and it may be a bug:** class 2 (and the 21 class 4 rows with shelter costs). Whether it is an engine bug or a modelling difference depends on what the `homeless_shelter_deduction` input is meant to mean, which is a product decision for a human. It is labelled a modelling difference here only because the engine follows its documented input contract; it is raised as the candidate ticket below and must not be read as cleared.
- **Oracle bugs found: none.**
- **Candidate engine ticket (needs a human decision, `engine/` only, not in this PR):** *Homeless households with higher shelter costs.* When `homeless_shelter_deduction` is true and `shelter_costs_cents` is above zero, the engine ignores the costs. 7 CFR 273.9(d)(6)(i) lets the household claim actual costs instead "if actual costs are higher and verified". On 98 rows (77 in class 2 and the 21 class 4 rows with shelter costs) the excess shelter deduction would pay more, by up to $701 a month, and on 3 rows it changes ineligible to eligible. Options for the human: return INCONCLUSIVE with the reason "verified actual shelter costs may give a higher deduction (7 CFR 273.9(d)(6)(i))", or add an input for verified costs and take the higher deduction. Either is favour-only. It does not reduce any benefit.

## What E2 does not show

- One State stands in for the 48 States and D.C. State options other than the federal defaults (standard utility allowances, standard medical deductions, child support exclusions, broad-based categorical eligibility) are not compared, because the engine returns INCONCLUSIVE for them.
- The corpus is synthetic (CONSTRUCTED). It is built to hit every rounding branch, which makes rounding-granularity rows far more common than in real cases, where most amounts are whole dollars.
- The oracle is a second opinion, not an answer key. Where the two differ, the label says whose reading is closer to the regulation text, and a human decides.
