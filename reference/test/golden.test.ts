import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";
import { parse } from "yaml";

import { calculate, type Household, type Options } from "../src/calc.js";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const golden = parse(readFileSync(join(ROOT, "data", "golden", "households.yaml"), "utf8"), {
  merge: true,
});

interface GoldenCase {
  id: string;
  household: Household;
  options?: Options;
  expected: {
    status: string;
    allotment_cents: number | null;
    net_income_cents?: number;
    if_costs_verified_allotment_cents?: number;
  };
}

describe("golden households", () => {
  const cases: GoldenCase[] = golden.cases;

  it("has the full golden set with unique ids", () => {
    expect(cases.length).toBeGreaterThanOrEqual(18);
    expect(new Set(cases.map((c) => c.id)).size).toBe(cases.length);
  });

  for (const c of cases) {
    it(c.id, () => {
      const result = calculate(c.household, c.options ?? {});
      expect(result.status).toBe(c.expected.status);
      const big = (v: number | null | undefined) => (v === null || v === undefined ? null : BigInt(v));
      expect(result.allotment_cents).toBe(big(c.expected.allotment_cents));
      // A case without an expected net income is one that stops before any arithmetic, so the
      // reference must not have computed one either. Nothing is skipped silently.
      expect(result.net_income_cents).toBe(big(c.expected.net_income_cents));
      // 7 CFR 273.9(d)(6)(i): the higher allotment unverified actual costs would give, else null.
      expect(result.if_costs_verified_allotment_cents).toBe(big(c.expected.if_costs_verified_allotment_cents));
    });
  }
});
