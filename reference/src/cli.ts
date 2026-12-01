// Reads JSON lines {"id", "household", "options"} on stdin and writes one JSON line per input:
// {"id", "status", "allotment_cents", "net_income_cents"}. Used by tools/compare_engines.py.

import { createInterface } from "node:readline";

import { calculate } from "./calc.js";

const lines = createInterface({ input: process.stdin, crlfDelay: Infinity });
for await (const line of lines) {
  if (line.trim() === "") continue;
  const { id, household, options } = JSON.parse(line);
  const r = calculate(household, options ?? {});
  process.stdout.write(
    JSON.stringify({ id, status: r.status, allotment_cents: r.allotment_cents, net_income_cents: r.net_income_cents }) + "\n",
  );
}
