// The reference calculation: one data-driven pipeline of steps over a working record.
// Written from docs/SPEC.md section 4 and 7 CFR 273.8 to 273.10, not from the Python engine.

import { downToDollar, max, min, upToDollar, wholeDollars, type Cents } from "./money.js";
import { constants, tablesFor, type Tables } from "./tables.js";

export interface Household {
  fiscal_year: number;
  area?: string;
  unit_size: number;
  elderly_or_disabled_members?: number;
  earned_income_cents?: number;
  unearned_income_cents?: number;
  dependent_care_cents?: number;
  child_support_paid_cents?: number;
  medical_expenses_cents?: number;
  shelter_costs_cents?: number;
  homeless_shelter_deduction?: boolean;
  assets_cents?: number | null;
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
  allotment_cents: number | null;
  net_income_cents: number | null;
  unknowns: string[];
  failures: string[];
}

interface Work {
  h: Required<Omit<Household, "assets_cents" | "categorically_eligible">> & {
    assets_cents: number | null;
    categorically_eligible: boolean | null;
  };
  o: Required<Options>;
  t: Tables;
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
  if (BigInt(w.h.assets_cents) > w.t.assetLimit(w.elderly)) failed(w, "assets over the limit");
};

const grossIncome: Step = (w) => {
  w.earned = wholeDollars(BigInt(w.h.earned_income_cents));
  w.gross = w.earned + wholeDollars(BigInt(w.h.unearned_income_cents));
};

const grossTest: Step = (w) => {
  // 7 CFR 273.9(a): no gross test for categorically eligible or elderly/disabled households.
  if (w.h.categorically_eligible === true || w.elderly) return;
  if (w.gross > w.t.grossLimit(w.h.area, w.h.unit_size)) failed(w, "gross income over 130%");
};

const netIncome: Step = (w) => {
  const k = constants();
  const { h, t } = w;
  const deductions: Cents[] = [
    wholeDollars(w.earned * k.earnedPercent, 100n),
    t.standardDeduction(h.area, h.unit_size),
    w.elderly ? wholeDollars(max(0n, BigInt(h.medical_expenses_cents) - k.medicalThreshold)) : 0n,
    wholeDollars(BigInt(h.dependent_care_cents)),
    w.o.child_support === "deduction" ? wholeDollars(BigInt(h.child_support_paid_cents)) : 0n,
    h.homeless_shelter_deduction ? t.homelessDeduction(h.area) : 0n,
  ];
  const adjusted = wholeDollars(max(0n, deductions.reduce((rest, d) => rest - d, w.gross)));
  let shelter = 0n;
  const costs = BigInt(h.shelter_costs_cents);
  if (!h.homeless_shelter_deduction && costs > 0n) {
    const half = wholeDollars(adjusted * k.shelterSharePercent, 100n);
    const excess = wholeDollars(max(0n, costs - half));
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
  const k = constants();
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
  if ((h.child_support_paid_cents ?? 0) > 0 && o.child_support !== "deduction")
    why.push("child support option not modelled");
  if (h.initial_month) why.push("prorated initial month");
  return why;
}

export function calculate(household: Household, options: Options = {}): Outcome {
  const o: Required<Options> = {
    income_rounding: options.income_rounding ?? "whole_dollars",
    net_30pct_rounding: options.net_30pct_rounding ?? "round_30pct_up",
    child_support: options.child_support ?? null,
  };
  const early = undecidable(household, o);
  const t = tablesFor(household.fiscal_year);
  if (t === null) early.push(`no tables for fiscal year ${household.fiscal_year}`);
  if (early.length > 0 || t === null)
    return { status: "INCONCLUSIVE", allotment_cents: null, net_income_cents: null, unknowns: early, failures: [] };

  const w: Work = {
    h: {
      fiscal_year: household.fiscal_year,
      area: household.area ?? "contiguous",
      unit_size: household.unit_size,
      elderly_or_disabled_members: household.elderly_or_disabled_members ?? 0,
      earned_income_cents: household.earned_income_cents ?? 0,
      unearned_income_cents: household.unearned_income_cents ?? 0,
      dependent_care_cents: household.dependent_care_cents ?? 0,
      child_support_paid_cents: household.child_support_paid_cents ?? 0,
      medical_expenses_cents: household.medical_expenses_cents ?? 0,
      shelter_costs_cents: household.shelter_costs_cents ?? 0,
      homeless_shelter_deduction: household.homeless_shelter_deduction ?? false,
      assets_cents: household.assets_cents ?? null,
      categorically_eligible: household.categorically_eligible ?? null,
      program: household.program ?? "regular",
      utilities: household.utilities ?? "actual",
      initial_month: household.initial_month ?? false,
    },
    o,
    t,
    elderly: (household.elderly_or_disabled_members ?? 0) > 0,
    gross: 0n,
    earned: 0n,
    net: null,
    unknowns: [],
    failures: [],
  };
  for (const step of PIPELINE) step(w);

  const net = w.net === null ? null : Number(w.net);
  if (w.failures.length > 0)
    return { status: "INELIGIBLE", allotment_cents: 0, net_income_cents: net, unknowns: w.unknowns, failures: w.failures };
  if (w.unknowns.length > 0)
    return { status: "INCONCLUSIVE", allotment_cents: null, net_income_cents: net, unknowns: w.unknowns, failures: [] };
  return { status: "ELIGIBLE", allotment_cents: Number(benefit(w)), net_income_cents: net, unknowns: [], failures: [] };
}
