import { describe, expect, it } from "vitest";

import { calculate, type Household } from "../src/calc.js";

// 7 CFR 273.9(d)(6)(i): "a homeless household may choose to claim actual costs under paragraph
// (d)(6)(ii) of this section instead of the homeless shelter deduction if actual costs are higher
// and verified." One person earning $800, homeless (golden G19 to G21).
const base: Household = {
  fiscal_year: 2027,
  unit_size: 1,
  earned_income_cents: 80_000,
  homeless_shelter_deduction: true,
  assets_cents: 0,
};

describe("a homeless household's actual shelter costs", () => {
  it("are claimed when verified and higher", () => {
    // $423 before shelter; $600 - $211.50 = $388.50 -> $389; net $34; $306 - $11 = $295.
    const r = calculate({ ...base, shelter_costs_cents: 60_000, shelter_costs_verified: true });
    expect(r.status).toBe("ELIGIBLE");
    expect(r.allotment_cents).toBe(29_500n);
    expect(r.net_income_cents).toBe(3_400n);
    expect(r.if_costs_verified_allotment_cents).toBeNull();
  });

  it("are not claimed when unverified, and the higher amount is reported", () => {
    const h: Household = { ...base, shelter_costs_cents: 60_000 };
    for (const household of [h, { ...h, shelter_costs_verified: null }, { ...h, shelter_costs_verified: false }]) {
      const r = calculate(household);
      // $800 - $160 - $217 - $205.66 = $217.34 -> $217; $306 - $66 = $240.
      expect(r.allotment_cents).toBe(24_000n);
      expect(r.net_income_cents).toBe(21_700n);
      expect(r.if_costs_verified_allotment_cents).toBe(29_500n);
    }
  });

  it("are not claimed when verified but lower", () => {
    // $300 - $211.50 = $88.50 -> $89; net $334; $306 - $101 = $205 < $240.
    const r = calculate({ ...base, shelter_costs_cents: 30_000, shelter_costs_verified: true });
    expect(r.allotment_cents).toBe(24_000n);
    expect(r.net_income_cents).toBe(21_700n);
    expect(r.if_costs_verified_allotment_cents).toBeNull();
    const unverified = calculate({ ...base, shelter_costs_cents: 30_000 });
    expect(unverified.if_costs_verified_allotment_cents).toBeNull();
  });

  it("change nothing without the homeless deduction", () => {
    const h = { ...base, homeless_shelter_deduction: false, shelter_costs_cents: 60_000 };
    expect(calculate({ ...h, shelter_costs_verified: true })).toEqual(calculate(h));
  });

  it("can make the household eligible once verified", () => {
    // One elderly person, $2,000 unearned, not categorically eligible. Homeless: $1,577 net >
    // $1,330. Actual: $1,783; $1,500 - $891.50 = $608.50 -> $609 (no cap); net $1,174; $25 minimum.
    const h: Household = {
      ...base,
      elderly_or_disabled_members: 1,
      earned_income_cents: 0,
      unearned_income_cents: 200_000,
      shelter_costs_cents: 150_000,
      categorically_eligible: false,
    };
    const unverified = calculate(h);
    expect(unverified.status).toBe("INELIGIBLE");
    expect(unverified.if_costs_verified_allotment_cents).toBe(2_500n);
    const verified = calculate({ ...h, shelter_costs_verified: true });
    expect(verified.status).toBe("ELIGIBLE");
    expect(verified.allotment_cents).toBe(2_500n);
    expect(verified.net_income_cents).toBe(117_400n);
  });

  it("are not read for a household the federal formula cannot settle", () => {
    const r = calculate({
      ...base,
      program: "mfip",
      shelter_costs_cents: 2 ** 60,
      shelter_costs_verified: true,
    });
    expect(r.status).toBe("INCONCLUSIVE");
    expect(r.if_costs_verified_allotment_cents).toBeNull();
  });
});
