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
