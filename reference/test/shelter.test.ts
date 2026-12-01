import { describe, expect, it } from "vitest";

import { calculate } from "../src/calc.js";

// The QC FY2024 unit from T-012: one elderly person, gross $1,637, shelter costs $1,912.
// USDA's constructed values: excess shelter deduction $1,193, benefit $217.
describe("excess shelter deduction is rounded once", () => {
  it("gives USDA's benefit for the QC unit", () => {
    const r = calculate({
      fiscal_year: 2024,
      unit_size: 1,
      elderly_or_disabled_members: 1,
      unearned_income_cents: 163_700,
      shelter_costs_cents: 191_200,
      assets_cents: 0,
      categorically_eligible: true,
    });
    // $1,439 adjusted; $1,912 - $719.50 = $1,192.50 -> $1,193; net $246; $291 - $74 = $217.
    expect(r.net_income_cents).toBe(24_600n);
    expect(r.allotment_cents).toBe(21_700n);
  });
});
