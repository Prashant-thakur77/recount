import { describe, expect, it } from "vitest";

import { calculate } from "../src/calc.js";

describe("fiscal years without a large-household cap (FY2024)", () => {
  it("keeps adding the per-person increment instead of crashing", () => {
    const r = calculate({ fiscal_year: 2024, unit_size: 20, assets_cents: 0, categorically_eligible: true });
    expect(r.status).toBe("ELIGIBLE");
    expect(r.allotment_cents).toBe(175_100n + 12n * 21_900n); // $1,751 for 8, + $219 each
  });

  it("still applies the FY2027 cap", () => {
    const r = calculate({ fiscal_year: 2027, unit_size: 20, assets_cents: 0, categorically_eligible: true });
    expect(r.allotment_cents).toBe(388_700n);
  });
});
