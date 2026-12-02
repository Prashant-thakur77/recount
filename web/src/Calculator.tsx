import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";

import { Ask } from "./Ask";
import { calculate, fetchFixtures, type Fixture, type Household, type Line, type Options, type Result } from "./api";
import { centsToInput, formatCents, parseDollars } from "./money";

const AREAS: Array<[string, string]> = [
  ["contiguous", "48 States and D.C."],
  ["alaska_urban", "Alaska (urban)"],
  ["alaska_rural_1", "Alaska (rural 1)"],
  ["alaska_rural_2", "Alaska (rural 2)"],
  ["hawaii", "Hawaii"],
  ["guam", "Guam"],
  ["virgin_islands", "U.S. Virgin Islands"],
];

type MoneyField =
  | "earned_income_cents"
  | "unearned_income_cents"
  | "dependent_care_cents"
  | "child_support_paid_cents"
  | "medical_expenses_cents"
  | "shelter_costs_cents"
  | "assets_cents";

const MONEY: Array<[MoneyField, string, string]> = [
  ["earned_income_cents", "Earned income", "Wages and self-employment, per month"],
  ["unearned_income_cents", "Unearned income", "Benefits, pensions, support received, per month"],
  ["dependent_care_cents", "Dependent care", "Child or adult care paid so someone can work or train"],
  ["child_support_paid_cents", "Child support paid", "Legally obligated payments made by the household"],
  ["medical_expenses_cents", "Medical costs", "Out-of-pocket costs of elderly or disabled members"],
  ["shelter_costs_cents", "Shelter costs", "Rent or mortgage, taxes, insurance and utilities paid"],
  ["assets_cents", "Countable assets", "Leave empty if not known"],
];

interface Form {
  fiscalYear: number;
  area: string;
  unit_size: string;
  elderly: string;
  money: Record<MoneyField, string>;
  homeless: boolean;
  costsVerified: boolean;
  categorical: "unknown" | "yes" | "no";
  rounding: Options["net_30pct_rounding"];
  childSupport: "unknown" | "deduction" | "exclusion";
  program: Household["program"];
  utilities: Household["utilities"];
  initialMonth: boolean;
  incomeRounding: Options["income_rounding"];
}

const EMPTY: Form = {
  fiscalYear: 2027,
  area: "contiguous",
  unit_size: "3",
  elderly: "0",
  money: {
    earned_income_cents: "",
    unearned_income_cents: "",
    dependent_care_cents: "",
    child_support_paid_cents: "",
    medical_expenses_cents: "",
    shelter_costs_cents: "",
    assets_cents: "0",
  },
  homeless: false,
  costsVerified: false,
  categorical: "unknown",
  rounding: "round_30pct_up",
  childSupport: "unknown",
  program: "regular",
  utilities: "actual",
  initialMonth: false,
  incomeRounding: "whole_dollars",
};

function fromFixture(f: Fixture): Form {
  const h = f.household;
  const money = { ...EMPTY.money };
  for (const [field] of MONEY) {
    const value = h[field];
    money[field] = field === "assets_cents" && value === null ? "" : centsToInput(value ?? 0);
  }
  if (h.assets_cents === 0) money.assets_cents = "0";
  if (h.assets_cents === undefined || h.assets_cents === null) money.assets_cents = "";
  // Every fact the fixture carries comes through, so it is calculated as the household it is.
  return {
    fiscalYear: h.fiscal_year,
    area: h.area ?? "contiguous",
    unit_size: String(h.unit_size),
    elderly: String(h.elderly_or_disabled_members ?? 0),
    money,
    homeless: h.homeless_shelter_deduction ?? false,
    costsVerified: h.shelter_costs_verified ?? false,
    categorical: h.categorically_eligible === true ? "yes" : h.categorically_eligible === false ? "no" : "unknown",
    rounding: f.options.net_30pct_rounding ?? "round_30pct_up",
    childSupport: f.options.child_support ?? "unknown",
    program: h.program ?? "regular",
    utilities: h.utilities ?? "actual",
    initialMonth: h.initial_month ?? false,
    incomeRounding: f.options.income_rounding ?? "whole_dollars",
  };
}

function toRequest(form: Form): { household: Household; options: Options } | string {
  const size = Number(form.unit_size);
  const elderly = Number(form.elderly);
  if (!Number.isInteger(size) || size < 1 || size > 60) return "Household size must be a whole number from 1 to 60.";
  if (!Number.isInteger(elderly) || elderly < 0 || elderly > size)
    return "Elderly or disabled members must be between 0 and the household size.";
  const cents: Partial<Record<MoneyField, number | null>> = {};
  for (const [field, label] of MONEY) {
    const text = form.money[field];
    if (field === "assets_cents" && text.trim() === "") {
      cents[field] = null;
      continue;
    }
    const value = parseDollars(text);
    if (value === null) return `${label}: enter a dollar amount such as 1,250 or 1250.50.`;
    cents[field] = value;
  }
  return {
    household: {
      fiscal_year: form.fiscalYear,
      area: form.area,
      unit_size: size,
      elderly_or_disabled_members: elderly,
      earned_income_cents: cents.earned_income_cents ?? 0,
      unearned_income_cents: cents.unearned_income_cents ?? 0,
      dependent_care_cents: cents.dependent_care_cents ?? 0,
      child_support_paid_cents: cents.child_support_paid_cents ?? 0,
      medical_expenses_cents: cents.medical_expenses_cents ?? 0,
      shelter_costs_cents: cents.shelter_costs_cents ?? 0,
      homeless_shelter_deduction: form.homeless,
      // Only a homeless household has the choice (7 CFR 273.9(d)(6)(i)); otherwise unstated.
      ...(form.homeless ? { shelter_costs_verified: form.costsVerified } : {}),
      assets_cents: cents.assets_cents ?? null,
      categorically_eligible: form.categorical === "unknown" ? null : form.categorical === "yes",
      program: form.program,
      utilities: form.utilities,
      initial_month: form.initialMonth,
    },
    options: {
      income_rounding: form.incomeRounding,
      net_30pct_rounding: form.rounding,
      child_support: form.childSupport === "unknown" ? null : form.childSupport,
    },
  };
}

function Field({ label, hint, children, id }: { label: string; hint?: string; children: ReactNode; id: string }) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children}
      {hint ? (
        <p className="hint" id={`${id}-hint`}>
          {hint}
        </p>
      ) : null}
    </div>
  );
}

export function Calculator() {
  const uid = useId();
  const [fixtures, setFixtures] = useState<Fixture[]>([]);
  const [fixtureId, setFixtureId] = useState("");
  const [form, setForm] = useState<Form>(EMPTY);
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Kept apart from `error`, which belongs to the inputs: editing a household must not hide that
  // the demo households failed to load.
  const [fixturesError, setFixturesError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const latest = useRef(0);

  function loadFixtures() {
    setFixturesError(null);
    fetchFixtures()
      .then(setFixtures)
      .catch((e: Error) => setFixturesError(`Could not load demo households: ${e.message}`));
  }

  useEffect(loadFixtures, []);

  async function run(next: Form) {
    // Each run gets a number; only the newest one may show its outcome, so a slow earlier
    // request can never replace the result for the household now on screen.
    const ticket = ++latest.current;
    const request = toRequest(next);
    if (typeof request === "string") {
      setResult(null);
      setError(request);
      setBusy(false); // this run is now the newest, and it is finished
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const outcome = await calculate(request.household, request.options);
      if (ticket === latest.current) setResult(outcome);
    } catch (e) {
      if (ticket === latest.current) {
        setResult(null);
        setError(`The calculation failed: ${(e as Error).message}`);
      }
    } finally {
      if (ticket === latest.current) setBusy(false);
    }
  }

  function loadFixture(id: string) {
    setFixtureId(id);
    const fixture = fixtures.find((f) => f.id === id);
    if (!fixture) return;
    const next = fromFixture(fixture);
    setForm(next);
    void run(next);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void run(form);
  }

  const set = <K extends keyof Form>(key: K, value: Form[K]) => {
    // A result belongs to the inputs it was worked out from. Any edit retires the run in flight
    // (its ticket is no longer the newest) and clears the answer and message on screen.
    latest.current += 1;
    setBusy(false);
    setResult(null);
    setError(null);
    setForm((f) => ({ ...f, [key]: value }));
  };
  const id = (name: string) => `${uid}-${name}`;

  return (
    <div className="calculator">
      <section className="panel form-panel" aria-labelledby={id("form-title")}>
        <h1 id={id("form-title")}>Calculate a SNAP allotment</h1>
        <p className="lede">
          Fiscal year {form.fiscalYear} (1 October {form.fiscalYear - 1} to 30 September {form.fiscalYear}). Amounts are
          per month.
        </p>

        <Field id={id("fixture")} label="Start from a demo household" hint="Constructed examples with worked answers.">
          <select
            id={id("fixture")}
            value={fixtureId}
            onChange={(e) => loadFixture(e.target.value)}
            aria-describedby={`${id("fixture")}-hint`}
          >
            <option value="">Choose a household…</option>
            {fixtures.map((f) => (
              <option key={f.id} value={f.id}>
                {f.title}
              </option>
            ))}
          </select>
        </Field>
        {fixturesError ? (
          <div className="error" role="alert">
            <p>{fixturesError}</p>
            <button type="button" onClick={loadFixtures}>
              Load demo households again
            </button>
          </div>
        ) : null}

        <form onSubmit={submit} noValidate>
          <fieldset>
            <legend>Household</legend>
            <div className="grid">
              <Field id={id("area")} label="Where">
                <select id={id("area")} value={form.area} onChange={(e) => set("area", e.target.value)}>
                  {AREAS.map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </Field>
              <Field id={id("size")} label="People in the household">
                <input
                  id={id("size")}
                  inputMode="numeric"
                  value={form.unit_size}
                  onChange={(e) => set("unit_size", e.target.value)}
                />
              </Field>
              <Field id={id("elderly")} label="Members 60+ or with a disability">
                <input
                  id={id("elderly")}
                  inputMode="numeric"
                  value={form.elderly}
                  onChange={(e) => set("elderly", e.target.value)}
                />
              </Field>
            </div>
          </fieldset>

          <fieldset>
            <legend>Income, costs and assets (dollars)</legend>
            <div className="grid">
              {MONEY.map(([field, label, hint]) => (
                <Field key={field} id={id(field)} label={label} hint={hint}>
                  <input
                    id={id(field)}
                    inputMode="decimal"
                    autoComplete="off"
                    value={form.money[field]}
                    aria-describedby={`${id(field)}-hint`}
                    onChange={(e) => set("money", { ...form.money, [field]: e.target.value })}
                  />
                </Field>
              ))}
            </div>
            <div className="check">
              <input
                type="checkbox"
                id={id("homeless")}
                checked={form.homeless}
                onChange={(e) => set("homeless", e.target.checked)}
              />
              <label htmlFor={id("homeless")}>Homeless household taking the homeless shelter deduction</label>
            </div>
            {form.homeless ? (
              <>
                <div className="check">
                  <input
                    type="checkbox"
                    id={id("verified")}
                    checked={form.costsVerified}
                    aria-describedby={`${id("verified")}-hint`}
                    onChange={(e) => set("costsVerified", e.target.checked)}
                  />
                  <label htmlFor={id("verified")}>Shelter costs are verified</label>
                </div>
                <p className="hint" id={`${id("verified")}-hint`}>
                  A homeless household may claim its actual shelter costs instead of the homeless shelter deduction if
                  they are higher and verified (7 CFR 273.9(d)(6)(i)).
                </p>
              </>
            ) : null}
          </fieldset>

          <fieldset>
            <legend>Facts and State options</legend>
            <div className="grid">
              <Field id={id("cat")} label="Categorically eligible (TANF, SSI or the State's BBCE)?">
                <select
                  id={id("cat")}
                  value={form.categorical}
                  onChange={(e) => set("categorical", e.target.value as Form["categorical"])}
                >
                  <option value="unknown">Not known</option>
                  <option value="yes">Yes</option>
                  <option value="no">No</option>
                </select>
              </Field>
              <Field id={id("cs")} label="How the State treats child support paid">
                <select
                  id={id("cs")}
                  value={form.childSupport}
                  onChange={(e) => set("childSupport", e.target.value as Form["childSupport"])}
                >
                  <option value="unknown">Not known</option>
                  <option value="deduction">Deduction</option>
                  <option value="exclusion">Exclusion</option>
                </select>
              </Field>
              <Field id={id("round")} label="Rounding of 30% of net income">
                <select
                  id={id("round")}
                  value={form.rounding}
                  onChange={(e) => set("rounding", e.target.value as Options["net_30pct_rounding"])}
                >
                  <option value="round_30pct_up">Round 30% up (273.10(e)(2)(ii)(A)(1))</option>
                  <option value="round_allotment_down">Round the allotment down ((A)(2))</option>
                </select>
              </Field>
              <Field id={id("income-round")} label="Rounding of income">
                <select
                  id={id("income-round")}
                  value={form.incomeRounding}
                  onChange={(e) => set("incomeRounding", e.target.value as Options["income_rounding"])}
                >
                  <option value="whole_dollars">Whole dollars (273.10(e)(1)(ii)(A))</option>
                  <option value="state_tanf_procedure">The State's TANF procedure ((B))</option>
                </select>
              </Field>
              <Field id={id("program")} label="Program">
                <select
                  id={id("program")}
                  value={form.program}
                  onChange={(e) => set("program", e.target.value as Household["program"])}
                >
                  <option value="regular">Regular SNAP</option>
                  <option value="mfip">Minnesota Family Investment Program</option>
                  <option value="ssi_cap">SSI Combined Application Project</option>
                </select>
              </Field>
              <Field id={id("utilities")} label="Utility costs">
                <select
                  id={id("utilities")}
                  value={form.utilities}
                  onChange={(e) => set("utilities", e.target.value as Household["utilities"])}
                >
                  <option value="actual">Actual costs, included in shelter costs</option>
                  <option value="state_sua">The State standard utility allowance</option>
                </select>
              </Field>
            </div>
            <div className="check">
              <input
                type="checkbox"
                id={id("initial")}
                checked={form.initialMonth}
                onChange={(e) => set("initialMonth", e.target.checked)}
              />
              <label htmlFor={id("initial")}>This is the household's initial month (benefits are prorated)</label>
            </div>
          </fieldset>

          <button type="submit" className="primary" disabled={busy}>
            {busy ? "Calculating…" : "Calculate"}
          </button>
        </form>
      </section>

      <section className="panel result-panel" aria-labelledby={id("result-title")} aria-live="polite">
        <h2 id={id("result-title")}>Result</h2>
        {error ? (
          <p className="error" role="alert">
            {error}
          </p>
        ) : null}
        {result ? <ResultView result={result} /> : <p className="empty">Choose a demo household or enter one, then Calculate.</p>}
      </section>

      <Ask request={toRequest(form)} />
    </div>
  );
}

const STATUS_TEXT = {
  ELIGIBLE: "Eligible",
  INELIGIBLE: "Not eligible",
  INCONCLUSIVE: "Cannot be settled by the federal formula",
} as const;

function ResultView({ result }: { result: Result }) {
  // An ineligible result can also carry unknowns (for example assets); show both, never one.
  const reasons = [...result.ineligible_reasons, ...result.inconclusive_reasons];
  return (
    <div className="result">
      <div className={`total status-${result.status.toLowerCase()}`}>
        <p className="status">{STATUS_TEXT[result.status]}</p>
        <p className="amount" data-testid="allotment">
          {result.allotment_cents === null ? "No amount" : formatCents(result.allotment_cents)}
          {result.allotment_cents !== null ? <span className="per"> / month</span> : null}
        </p>
      </div>
      {result.if_costs_verified_allotment_cents !== null ? (
        <p className="if-verified" data-testid="if-verified">
          If the shelter costs are verified, the household can claim them instead of the homeless shelter deduction
          (7 CFR 273.9(d)(6)(i)): {formatCents(result.if_costs_verified_allotment_cents)} / month. This amount is not
          paid until the costs are verified.
        </p>
      ) : null}
      {reasons.length > 0 ? (
        <ul className="reasons">
          {reasons.map((r) => (
            <li key={r}>{r}</li>
          ))}
        </ul>
      ) : null}
      {result.lines.length > 0 ? (
        <ol className="lines" aria-label="How the amount was worked out">
          {result.lines.map((line, index) => (
            <LineRow key={`${line.id}-${index}`} line={line} />
          ))}
        </ol>
      ) : null}
    </div>
  );
}

/** The engine writes notes in cents ("costs 128300 - half of income 57700 = 70600 cents"). */
export function readableNote(note: string): string {
  if (!/\bcents\b/.test(note)) return note; // only notes the engine writes in cents
  return note.replace(/\b\d+\b(?!%)/g, (n) => formatCents(Number(n))).replace(/ cents\b/g, "");
}

function LineRow({ line }: { line: Line }) {
  const isTest = line.kind === "test";
  return (
    <li className={`line kind-${line.kind}`} data-line={line.id}>
      <div className="line-head">
        <span className="line-label">{line.label}</span>
        <span className="line-amount">
          {isTest ? (line.amount_cents ? `limit ${formatCents(line.amount_cents)}` : "applies") : formatCents(line.amount_cents)}
        </span>
      </div>
      {line.note ? <p className="line-note">{readableNote(line.note)}</p> : null}
      <details>
        <summary>
          <span className="cite">{line.rule}</span>
          {line.rounding ? <span className="rounding"> · rounded: {line.rounding.split(" ")[0]}</span> : null}
        </summary>
        <blockquote cite={line.excerpt_id}>{line.excerpt}</blockquote>
        {line.param ? <p className="param">Value from {line.param}</p> : null}
      </details>
    </li>
  );
}
