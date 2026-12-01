// Reads the fiscal-year parameter files. Same data as the engine, separate code.

import { existsSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import type { Cents } from "./money.js";

const PARAMS = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "engine", "params");

type SizeTable = { by_size: number[]; each_additional: number };
type AllotmentTable = SizeTable & {
  each_additional_through_size: number;
  size_18_and_over: number;
};

export interface Tables {
  grossLimit(area: string, size: number): Cents;
  netLimit(area: string, size: number): Cents;
  maxAllotment(area: string, size: number): Cents;
  minimum(area: string): { cents: Cents; upToSize: number };
  standardDeduction(area: string, size: number): Cents;
  shelterCap(area: string): Cents;
  homelessDeduction(area: string): Cents;
  assetLimit(elderlyOrDisabled: boolean): Cents;
}

export interface Constants {
  earnedPercent: bigint;
  medicalThreshold: Cents;
  shelterSharePercent: bigint;
  netContributionPercent: bigint;
}

const INCOME_AREA: Record<string, string> = {
  contiguous: "contiguous",
  guam: "guam",
  virgin_islands: "virgin_islands",
  alaska_urban: "alaska",
  alaska_rural_1: "alaska",
  alaska_rural_2: "alaska",
  hawaii: "hawaii",
};

function sized(table: SizeTable, size: number): Cents {
  const printed = table.by_size.length;
  if (size <= printed) return BigInt(table.by_size[size - 1]!);
  return BigInt(table.by_size[printed - 1]!) + BigInt(size - printed) * BigInt(table.each_additional);
}

const cache = new Map<number, Tables | null>();

export function tablesFor(fiscalYear: number): Tables | null {
  if (cache.has(fiscalYear)) return cache.get(fiscalYear)!;
  const file = join(PARAMS, `fy${fiscalYear}.json`);
  if (!existsSync(file)) {
    cache.set(fiscalYear, null);
    return null;
  }
  const p = JSON.parse(readFileSync(file, "utf8"));
  if (p.fiscal_year !== fiscalYear) throw new Error(`${file} holds fiscal year ${p.fiscal_year}`);
  const tables: Tables = {
    grossLimit: (area, size) => sized(p.income_limits.gross_130_percent.areas[INCOME_AREA[area]!], size),
    netLimit: (area, size) => sized(p.income_limits.net_100_percent.areas[INCOME_AREA[area]!], size),
    maxAllotment: (area, size) => {
      const t: AllotmentTable = p.max_allotment[area];
      return size > t.each_additional_through_size ? BigInt(t.size_18_and_over) : sized(t, size);
    },
    minimum: (area) => ({
      cents: BigInt(p.minimum_benefit.areas[area]),
      upToSize: p.minimum_benefit.max_unit_size,
    }),
    standardDeduction: (area, size) => {
      const bySize: number[] = p.standard_deduction.areas[INCOME_AREA[area]!].by_size;
      return BigInt(bySize[Math.min(size, bySize.length) - 1]!);
    },
    shelterCap: (area) => BigInt(p.excess_shelter_cap.areas[INCOME_AREA[area]!]),
    homelessDeduction: (area) => BigInt(p.homeless_shelter_deduction.areas[INCOME_AREA[area]!]),
    assetLimit: (ed) => BigInt(ed ? p.asset_limits.elderly_or_disabled_member : p.asset_limits.general),
  };
  cache.set(fiscalYear, tables);
  return tables;
}

export function constants(): Constants {
  const v = JSON.parse(readFileSync(join(PARAMS, "regulatory.json"), "utf8")).values;
  return {
    earnedPercent: BigInt(v.earned_income_deduction_percent.value),
    medicalThreshold: BigInt(v.medical_deduction_threshold_cents.value),
    shelterSharePercent: BigInt(v.shelter_income_share_percent.value),
    netContributionPercent: BigInt(v.net_income_contribution_percent.value),
  };
}
