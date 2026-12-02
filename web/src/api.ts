// Types mirror the API, which reuses the engine's own models.

export type Status = "ELIGIBLE" | "INELIGIBLE" | "INCONCLUSIVE";

export interface Household {
  fiscal_year: number;
  area: string;
  unit_size: number;
  elderly_or_disabled_members: number;
  earned_income_cents: number;
  unearned_income_cents: number;
  dependent_care_cents: number;
  child_support_paid_cents: number;
  medical_expenses_cents: number;
  shelter_costs_cents: number;
  homeless_shelter_deduction: boolean;
  /** 7 CFR 273.9(d)(6)(i): a homeless household may claim higher actual costs once verified. */
  shelter_costs_verified?: boolean | null;
  assets_cents: number | null;
  categorically_eligible: boolean | null;
  program: "regular" | "mfip" | "ssi_cap";
  utilities: "actual" | "state_sua";
  initial_month: boolean;
}

export interface Options {
  income_rounding: "whole_dollars" | "state_tanf_procedure";
  net_30pct_rounding: "round_30pct_up" | "round_allotment_down";
  child_support: "deduction" | "exclusion" | null;
}

export interface Line {
  id: string;
  label: string;
  kind: "income" | "deduction" | "subtotal" | "test" | "benefit";
  amount_cents: number;
  rule: string;
  excerpt_id: string;
  excerpt: string;
  param: string | null;
  rounding: string | null;
  note: string | null;
}

export interface Result {
  fiscal_year: number;
  unit_size: number;
  area: string;
  status: Status;
  allotment_cents: number | null;
  lines: Line[];
  inconclusive_reasons: string[];
  ineligible_reasons: string[];
  /** The higher allotment a homeless household would get if its shelter costs were verified. */
  if_costs_verified_allotment_cents: number | null;
}

export interface Fixture {
  id: string;
  title: string;
  household: Partial<Household> & { fiscal_year: number; unit_size: number };
  options: Partial<Options>;
}

async function json<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const body = await response.text();
    throw new Error(`${response.status}: ${body.slice(0, 300)}`);
  }
  return (await response.json()) as T;
}

export const fetchFixtures = (): Promise<Fixture[]> =>
  fetch("/api/demo/fixtures").then((r) => json<Fixture[]>(r));

export const calculate = (household: Household, options: Options): Promise<Result> =>
  fetch("/api/calc", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ household, options }),
  }).then((r) => json<Result>(r));

// Published lookback runs (read-only).

export interface LookbackTotals {
  households_underpaid?: number;
  remedy_rows: number;
  remedy_total_cents: number;
}

export interface LookbackSummary {
  appeal: string;
  timeline: string;
  buggy_release: string;
  fixed_release: string;
  seed: number;
  window: string[];
  determinations: number;
  units: number;
  classes: Record<string, number>;
  households_underpaid: number;
  remedy_rows: number;
  remedy_total_cents: number;
  appellant: LookbackTotals;
  other_households: LookbackTotals;
  caseworker_queue_rows: number;
  verification_queue_rows?: number;
  adverse_actions: number;
  envelope_refusals: number;
  ledger_head: { seq: number; hash: string };
  stage?: "preview" | "proposed";
  appeal_state_at_run?: string | null;
}

export interface Checks {
  remedies_csv_sha256: boolean;
  totals_equal_summary: boolean;
}

export interface HouseholdMonth {
  month: string;
  issued_cents: number;
  correct_cents: number;
  remedy_cents: number;
}

export interface UnderpaidHousehold {
  unit_id: string;
  appellant: boolean;
  months: HouseholdMonth[];
  remedy_cents: number;
}

export interface HouseholdPage {
  total: number;
  offset: number;
  limit: number;
  items: UnderpaidHousehold[];
  checks: Checks;
  error: string | null;
  /** sha256 of the run's lookback.json: answers with different runs must not be shown as one. */
  run: string;
}

export interface QueueCase {
  record: string;
  issued_cents?: number;
  correct_cents?: number | null;
  issued?: string;
  fixed?: string;
  reference?: string;
  reasons?: string[];
}

export interface Queue {
  overpaid: QueueCase[];
  inconclusive: QueueCase[];
  disagreements: Disagreement[];
  needs_verification: Verification[];
  action: string;
  error: string | null;
}

export interface Outcome {
  status: string | null;
  allotment_cents: number | null;
}

export interface Verification {
  record: string;
  issued_cents: number;
  if_costs_verified_cents: number;
  rule: string;
}

export interface Disagreement {
  record: string;
  issued_cents: number;
  // Read from a published file: either may be missing or malformed, and the page must say so.
  fixed?: Outcome | null;
  reference?: Outcome | null;
}

export const fetchLookbacks = (): Promise<LookbackSummary[]> =>
  fetch("/api/lookbacks").then((r) => json<LookbackSummary[]>(r));

export interface LookbackAnswer {
  summary: LookbackSummary;
  checks: Checks;
  run: string;
}

export const fetchLookback = (appeal: string): Promise<LookbackAnswer> =>
  fetch(`/api/lookbacks/${encodeURIComponent(appeal)}`).then((r) => json<LookbackAnswer>(r));

export const fetchHouseholds = (appeal: string, offset: number, limit: number): Promise<HouseholdPage> =>
  fetch(`/api/lookbacks/${encodeURIComponent(appeal)}/households?offset=${offset}&limit=${limit}`).then((r) =>
    json<HouseholdPage>(r),
  );

export const fetchQueue = (appeal: string): Promise<Queue> =>
  fetch(`/api/lookbacks/${encodeURIComponent(appeal)}/queue`).then((r) => json<Queue>(r));

// Eval results (read-only), served as committed.

export interface Headline {
  label: string;
  value: number | string;
  unit: "rate" | "count" | "cents" | "text";
  target?: number | string;
  met?: boolean;
}

export interface EvalFile {
  file: string;
  /** null when the entry was not read (a symbolic link, or an unreadable file). */
  sha256: string | null;
  result: unknown;
  error: string | null;
  /** The raw file's URL, or null with the reason in download_refused. */
  download: string | null;
  download_refused: string | null;
}

export interface EvalsBody {
  results: EvalFile[];
  baseline: Record<string, unknown> | null;
  /** Why the regression floors cannot be shown (missing or damaged baseline.json). */
  baseline_error: string | null;
}

export const fetchEvals = (): Promise<EvalsBody> => fetch("/api/evals").then((r) => json<EvalsBody>(r));

export const fetchNegativeResults = (): Promise<{ file: string; markdown: string }> =>
  fetch("/api/evals/negative-results").then((r) => json<{ file: string; markdown: string }>(r));

// Ask Recount: an LLM explains the calculator's cited lines; the server checks the answer.

export interface Citation {
  line_id: string;
  excerpt_id: string;
  label: string;
  amount_cents: number;
  rule: string;
  excerpt: string;
}

export interface AskAnswer {
  status: "answered" | "declined";
  answer: string;
  reason: string | null;
  citations: Citation[];
  tool_calls: number;
  notice: string;
}

export type AskOutcome =
  | { kind: "answer"; body: AskAnswer }
  | { kind: "not_configured"; message: string }
  | { kind: "error"; message: string };

export async function askRecount(question: string, household: Household, options: Options): Promise<AskOutcome> {
  const response = await fetch("/api/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, household, options }),
  });
  if (response.status === 503 || response.status === 429) {
    const body = (await response.json().catch(() => ({}))) as { status?: string; message?: string };
    const message = body.message ?? `${response.status}: Ask Recount is not available.`;
    return body.status === "not_configured" ? { kind: "not_configured", message } : { kind: "error", message };
  }
  return { kind: "answer", body: await json<AskAnswer>(response) };
}
