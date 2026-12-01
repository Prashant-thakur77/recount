import { describe, expect, it } from "vitest";

import { downToDollar, upToDollar, wholeDollars } from "../src/money.js";
import { calculate } from "../src/calc.js";

describe("rounding rules", () => {
  it("rounds 1-49 cents down and 50-99 cents up", () => {
    expect(wholeDollars(149n)).toBe(100n);
    expect(wholeDollars(150n)).toBe(200n);
    expect(wholeDollars(177_900n * 20n, 100n)).toBe(35_600n); // 20% of $1,779 = $355.80
  });

  it("rounds 30% of net income up to the next dollar", () => {
    expect(upToDollar(44_800n * 30n, 100n)).toBe(13_500n); // $134.40 -> $135
    expect(upToDollar(0n)).toBe(0n);
    expect(upToDollar(100n)).toBe(100n);
  });

  it("rounds the allotment down, towards minus infinity", () => {
    expect(downToDollar(80_800n * 100n - 44_800n * 30n, 100n)).toBe(67_300n);
    expect(downToDollar(-1n)).toBe(-100n);
  });

  it("refuses to round a negative amount to whole dollars", () => {
    expect(() => wholeDollars(-1n)).toThrow(RangeError);
  });
});

describe("decisions", () => {
  it("lets a definite failure win over an unknown", () => {
    const r = calculate({ fiscal_year: 2027, unit_size: 1, unearned_income_cents: 300_000, categorically_eligible: false });
    expect(r.status).toBe("INELIGIBLE");
  });

  it("never guesses a missing fiscal year", () => {
    expect(calculate({ fiscal_year: 2031, unit_size: 1, assets_cents: 0 }).status).toBe("INCONCLUSIVE");
  });
});
