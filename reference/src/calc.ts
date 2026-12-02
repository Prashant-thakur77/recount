// The reference calculation: one data-driven pipeline of steps over a working record.
// Written from docs/SPEC.md section 4 and 7 CFR 273.8 to 273.10, not from the Python engine.

import { downToDollar, max, min, upToDollar, wholeDollars, type Cents } from "./money.js";
import { loadData, type Constants, type Data, type Tables } from "./tables.js";

/** A cent amount as given: a safe integer, a BigInt, or a decimal string for larger values. */
export type CentsInput = number | bigint | string;

export interface Household {
  fiscal_year: number;
  area?: string;
  unit_size: number;
  elderly_or_disabled_members?: number;
  earned_income_cents?: CentsInput;
  unearned_income_cents?: CentsInput;
  dependent_care_cents?: CentsInput;
  child_support_paid_cents?: CentsInput;
  medical_expenses_cents?: CentsInput;
  shelter_costs_cents?: CentsInput;
  homeless_shelter_deduction?: boolean;
  /** 7 CFR 273.9(d)(6)(i): whether the shelter costs are verified; null or absent when not stated. */
  shelter_costs_verified?: boolean | null;
  assets_cents?: CentsInput | null;
  categorically_eligible?: boolean | null;
  program?: "regular" | "mfip" | "ssi_cap";
  utilities?: "actual" | "state_sua";
  initial_month?: boolean;
}

export interface Options {
  income_rounding?: "whole_dollars" | "state_tanf_procedure";
  net_30pct_rounding?: "round_30pct_up" | "round_allotment_down";
  child_support?: "deduction" | "exclusion" | null;
}

export type Status = "ELIGIBLE" | "INELIGIBLE" | "INCONCLUSIVE";

export interface Outcome {
  status: Status;
  allotment_cents: Cents | null;
  net_income_cents: Cents | null;
  unknowns: string[];
  failures: string[];
  /** A homeless household's higher allotment if its unverified actual shelter costs were verified. */
  if_costs_verified_allotment_cents: Cents | null;
}

type Settled = Omit<Outcome, "if_costs_verified_allotment_cents">;

/** Converts an input amount to BigInt cents exactly; refuses an unsafe JavaScript number. */
export function toCents(value: CentsInput): Cents {
  if (typeof value === "bigint") return value;
  if (typeof value === "string") {
    if (!/^-?\d+$/.test(value)) throw new TypeError(`not an integer amount: ${value}`);
    return BigInt(value);
  }
  if (!Number.isSafeInteger(value)) throw new RangeError(`unsafe integer amount: ${value}`);
  return BigInt(value);
}

interface Amounts {
  earned_income_cents: Cents;
  unearned_income_cents: Cents;
  dependent_care_cents: Cents;
  child_support_paid_cents: Cents;
  medical_expenses_cents: Cents;
  shelter_costs_cents: Cents;
}

interface Work {
  h: {
    area: string;
    unit_size: number;
    homeless_shelter_deduction: boolean;
    assets_cents: Cents | null;
    categorically_eligible: boolean | null;
  } & Amounts;
  o: Required<Options>;
  t: Tables;
  k: Constants;
  elderly: boolean;
  gross: Cents;
  earned: Cents;
  net: Cents | null;
  unknowns: string[];
  failures: string[];
}

type Step = (w: Work) => void;

/** A test outcome where categorical eligibility could still remove the test. */
function failed(w: Work, what: string): void {
  if (w.h.categorically_eligible === null) w.unknowns.push(`${what}; categorical eligibility unknown`);
  else w.failures.push(what);
}

const assetTest: Step = (w) => {
  if (w.h.categorically_eligible === true) return; // 7 CFR 273.8(a)
  if (w.h.assets_cents === null) {
    w.unknowns.push("assets unknown");
    return;
  }
  if (w.h.assets_cents > w.t.assetLimit(w.elderly)) failed(w, "assets over the limit");
};

const grossIncome: Step = (w) => {
  w.earned = wholeDollars(w.h.earned_income_cents);
  w.gross = w.earned + wholeDollars(w.h.unearned_income_cents);
};

const grossTest: Step = (w) => {
  // 7 CFR 273.9(a): no gross test for categorically eligible or elderly/disabled households.
  if (w.h.categorically_eligible === true || w.elderly) return;
  if (w.gross > w.t.grossLimit(w.h.area, w.h.unit_size)) failed(w, "gross income over 130%");
};

const netIncome: Step = (w) => {
  const { h, t, k } = w;
  const deductions: Cents[] = [
    wholeDollars(w.earned * k.earnedPercent, 100n),
    t.standardDeduction(h.area, h.unit_size),
    w.elderly ? wholeDollars(max(0n, h.medical_expenses_cents - k.medicalThreshold)) : 0n,
    wholeDollars(h.dependent_care_cents),
    w.o.child_support === "deduction" ? wholeDollars(h.child_support_paid_cents) : 0n,
    h.homeless_shelter_deduction ? t.homelessDeduction(h.area) : 0n,
  ];
  const adjusted = wholeDollars(max(0n, deductions.reduce((rest, d) => rest - d, w.gross)));
  let shelter = 0n;
  const costs = h.shelter_costs_cents;
  if (!h.homeless_shelter_deduction && costs > 0n) {
    // One calculation, rounded once: costs minus the exact half of income (hundredths of a cent
    // as the numerator over 100), then whole dollars. Never round the half first.
    const over = costs * 100n - adjusted * k.shelterSharePercent;
    const excess = over > 0n ? wholeDollars(over, 100n) : 0n;
    shelter = w.elderly ? excess : min(excess, t.shelterCap(h.area));
  }
  w.net = wholeDollars(max(0n, adjusted - shelter));
};

const netTest: Step = (w) => {
  if (w.h.categorically_eligible === true) return;
  if (w.net! > w.t.netLimit(w.h.area, w.h.unit_size)) failed(w, "net income over 100%");
};

const PIPELINE: Step[] = [assetTest, grossIncome, grossTest, netIncome, netTest];

function benefit(w: Work): Cents {
  const { k } = w;
  const top = w.t.maxAllotment(w.h.area, w.h.unit_size);
  const share = w.net! * k.netContributionPercent; // hundredths of a cent
  let amount =
    w.o.net_30pct_rounding === "round_allotment_down"
      ? downToDollar(top * 100n - share, 100n)
      : top - upToDollar(share, 100n);
  amount = max(0n, amount);
  const minimum = w.t.minimum(w.h.area);
  if (w.h.unit_size <= minimum.upToSize) amount = max(amount, minimum.cents);
  return amount;
}

function undecidable(h: Household, o: Required<Options>): string[] {
  const why: string[] = [];
  if (h.program === "mfip" || h.program === "ssi_cap") why.push(`program ${h.program}`);
  if (h.utilities === "state_sua") why.push("state standard utility allowance");
  if (o.income_rounding === "state_tanf_procedure") why.push("state TANF income rounding");
  if (toCents(h.child_support_paid_cents ?? 0) > 0n && o.child_support !== "deduction")
    why.push("child support option not modelled");
  if (h.initial_month) why.push("prorated initial month");
  return why;
}

/** One pass of the pipeline for the household exactly as given. */
function once(data: Data, household: Household, options: Options): Settled {
  const o: Required<Options> = {
    income_rounding: options.income_rounding ?? "whole_dollars",
    net_30pct_rounding: options.net_30pct_rounding ?? "round_30pct_up",
    child_support: options.child_support ?? null,
  };
  const early = undecidable(household, o);
  const t = data.years.get(household.fiscal_year);
  if (t === undefined) early.push(`no tables for fiscal year ${household.fiscal_year}`);
  if (early.length > 0 || t === undefined)
    return { status: "INCONCLUSIVE", allotment_cents: null, net_income_cents: null, unknowns: early, failures: [] };

  const w: Work = {
    h: {
      area: household.area ?? "contiguous",
      unit_size: household.unit_size,
      homeless_shelter_deduction: household.homeless_shelter_deduction ?? false,
      assets_cents: household.assets_cents == null ? null : toCents(household.assets_cents),
      categorically_eligible: household.categorically_eligible ?? null,
      earned_income_cents: toCents(household.earned_income_cents ?? 0),
      unearned_income_cents: toCents(household.unearned_income_cents ?? 0),
      dependent_care_cents: toCents(household.dependent_care_cents ?? 0),
      child_support_paid_cents: toCents(household.child_support_paid_cents ?? 0),
      medical_expenses_cents: toCents(household.medical_expenses_cents ?? 0),
      shelter_costs_cents: toCents(household.shelter_costs_cents ?? 0),
    },
    o,
    t,
    k: data.constants,
    elderly: (household.elderly_or_disabled_members ?? 0) > 0,
    gross: 0n,
    earned: 0n,
    net: null,
    unknowns: [],
    failures: [],
  };
  for (const step of PIPELINE) step(w);

  if (w.failures.length > 0)
    return { status: "INELIGIBLE", allotment_cents: 0n, net_income_cents: w.net, unknowns: w.unknowns, failures: w.failures };
  if (w.unknowns.length > 0)
    return { status: "INCONCLUSIVE", allotment_cents: null, net_income_cents: w.net, unknowns: w.unknowns, failures: [] };
  return { status: "ELIGIBLE", allotment_cents: benefit(w), net_income_cents: w.net, unknowns: [], failures: [] };
}

/** What the household is paid: the allotment when eligible, otherwise nothing. */
const paid = (r: Settled): Cents => (r.status === "ELIGIBLE" ? (r.allotment_cents ?? 0n) : 0n);

/**
 * Pure calculation over loaded data: the same inputs and data always give the same outcome,
 * with no file access and no hidden state.
 *
 * 7 CFR 273.9(d)(6)(i): a household receiving the homeless shelter deduction cannot have its
 * shelter costs considered, "however, a homeless household may choose to claim actual costs ...
 * instead of the homeless shelter deduction if actual costs are higher and verified". With shelter
 * costs entered, the household is also worked out on its actual costs. Those are used only if
 * verified and they pay more (eligible, with a larger allotment); unverified, the higher amount is
 * reported beside the unchanged homeless result.
 */
export function calculateWith(data: Data, household: Household, options: Options = {}): Outcome {
  const withHomeless = once(data, household, options);
  // A household stopped before any arithmetic (net income null) is stopped either way, and its
  // amounts were never read; read the costs only once the pipeline has read them.
  if (!household.homeless_shelter_deduction || withHomeless.net_income_cents === null)
    return { ...withHomeless, if_costs_verified_allotment_cents: null };
  if (toCents(household.shelter_costs_cents ?? 0) <= 0n)
    return { ...withHomeless, if_costs_verified_allotment_cents: null };
  const withCosts = once(data, { ...household, homeless_shelter_deduction: false }, options);
  const higher = withCosts.status === "ELIGIBLE" && paid(withCosts) > paid(withHomeless);
  if (higher && household.shelter_costs_verified === true)
    return { ...withCosts, if_costs_verified_allotment_cents: null };
  return { ...withHomeless, if_costs_verified_allotment_cents: higher ? paid(withCosts) : null };
}

let defaultData: Data | undefined;

/** Convenience wrapper: loads the repository's parameter files once, then calls calculateWith. */
export function calculate(household: Household, options: Options = {}): Outcome {
  defaultData ??= loadData();
  return calculateWith(defaultData, household, options);
}
