// Reads the fiscal-year parameter files. Same data as the engine, separate code.

import { readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import type { Cents } from "./money.js";

export const PARAMS_DIR = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "engine", "params");

type SizeTable = { by_size: number[]; each_additional: number };
type AllotmentTable = SizeTable & {
  /** null when the year's table prints no large-household cap (FY2024). */
  each_additional_through_size: number | null;
  size_18_and_over: number | null;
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

function tablesFrom(p: any): Tables {
  return {
    grossLimit: (area, size) => sized(p.income_limits.gross_130_percent.areas[INCOME_AREA[area]!], size),
    netLimit: (area, size) => sized(p.income_limits.net_100_percent.areas[INCOME_AREA[area]!], size),
    maxAllotment: (area, size) => {
      const t: AllotmentTable = p.max_allotment[area];
      // Explicit null check: in JavaScript `size > null` is true, which would read a cap that
      // does not exist.
      const capped = t.each_additional_through_size !== null && size > t.each_additional_through_size;
      return capped && t.size_18_and_over !== null ? BigInt(t.size_18_and_over) : sized(t, size);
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
}

/** Everything the calculation reads, loaded once. The calculation itself never touches disk. */
export interface Data {
  years: ReadonlyMap<number, Tables>;
  constants: Constants;
}

export function loadData(dir: string = PARAMS_DIR): Data {
  const years = new Map<number, Tables>();
  for (const name of readdirSync(dir)) {
    const match = /^fy(\d{4})\.json$/.exec(name);
    if (!match) continue;
    const p = JSON.parse(readFileSync(join(dir, name), "utf8"));
    if (p.fiscal_year !== Number(match[1])) throw new Error(`${name} holds fiscal year ${p.fiscal_year}`);
    years.set(p.fiscal_year, tablesFrom(p));
  }
  const v = JSON.parse(readFileSync(join(dir, "regulatory.json"), "utf8")).values;
  return {
    years,
    constants: {
      earnedPercent: BigInt(v.earned_income_deduction_percent.value),
      medicalThreshold: BigInt(v.medical_deduction_threshold_cents.value),
      shelterSharePercent: BigInt(v.shelter_income_share_percent.value),
      netContributionPercent: BigInt(v.net_income_contribution_percent.value),
    },
  };
}
