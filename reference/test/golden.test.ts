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
  expected: { status: string; allotment_cents: number | null; net_income_cents?: number };
}

describe("golden households", () => {
  const cases: GoldenCase[] = golden.cases;

  it("has the full golden set", () => {
    expect(cases.length).toBeGreaterThanOrEqual(11);
  });

  for (const c of cases) {
    it(c.id, () => {
      const result = calculate(c.household, c.options ?? {});
      expect(result.status).toBe(c.expected.status);
      expect(result.allotment_cents).toBe(c.expected.allotment_cents);
      if (c.expected.net_income_cents !== undefined) {
        expect(result.net_income_cents).toBe(c.expected.net_income_cents);
      }
    });
  }
});
