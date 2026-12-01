// Reads JSON lines {"id", "household", "options"} on stdin and writes one JSON line per input:
// {"id", "status", "allotment_cents", "net_income_cents"}. Used by tools/compare_engines.py.
// Integers too large for a JavaScript number are read and written exactly.

import { createInterface } from "node:readline";

import { calculateWith } from "./calc.js";
import { amountJson as amount, parseExact } from "./json.js";
import { loadData } from "./tables.js";

const data = loadData();
const lines = createInterface({ input: process.stdin, crlfDelay: Infinity });
for await (const line of lines) {
  if (line.trim() === "") continue;
  const { id, household, options } = parseExact(line);
  const r = calculateWith(data, household, options ?? {});
  process.stdout.write(
    `{"id":${JSON.stringify(id)},"status":${JSON.stringify(r.status)},` +
      `"allotment_cents":${amount(r.allotment_cents)},"net_income_cents":${amount(r.net_income_cents)}}\n`,
  );
}
