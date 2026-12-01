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

describe("exact inputs", () => {
  it("keeps amounts beyond 2^53 exact", async () => {
    const { calculate } = await import("../src/calc.js");
    const r = calculate({
      fiscal_year: 2027,
      unit_size: 1,
      unearned_income_cents: "1152921504606868876",
      dependent_care_cents: "1152921504606846976",
      categorically_eligible: true,
    });
    // gross ...868.76 -> ...869.00; dependent care ...469.76 -> ...470.00; minus the $217 standard
    expect(r.net_income_cents).toBe(200n);
  });

  it("refuses an unsafe JavaScript number", async () => {
    const { toCents } = await import("../src/calc.js");
    expect(() => toCents(2 ** 60)).toThrow(RangeError);
    expect(toCents("1152921504606868876")).toBe(1152921504606868876n);
  });

  it("parses long integer literals without losing digits", async () => {
    const { parseExact } = await import("../src/json.js");
    expect(parseExact('{"a": 1152921504606868876, "b": [1, 2]}')).toEqual({ a: "1152921504606868876", b: [1, 2] });
  });

  it("is pure over explicit data", async () => {
    const { calculateWith } = await import("../src/calc.js");
    const { loadData } = await import("../src/tables.js");
    const data = loadData();
    const h = { fiscal_year: 2027, unit_size: 3, earned_income_cents: 177_900, dependent_care_cents: 5_200, shelter_costs_cents: 128_300, assets_cents: 0 };
    expect(calculateWith(data, h).allotment_cents).toBe(67_300n);
    expect(calculateWith({ ...data, years: new Map() }, h).status).toBe("INCONCLUSIVE");
  });
});
