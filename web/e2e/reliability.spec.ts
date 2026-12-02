import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";

import { expect, test } from "@playwright/test";

// The page must show exactly what evals/results/e1.json and evals/baseline.json say.
const raw = readFileSync(new URL("../../evals/results/e1.json", import.meta.url));
const e1 = JSON.parse(raw.toString("utf-8"));
const baseline = JSON.parse(readFileSync(new URL("../../evals/baseline.json", import.meta.url), "utf-8"));

const rate = (r: number) => {
  const millionths = Math.round(r * 1_000_000);
  return `${Math.trunc(millionths / 10_000)}.${String(millionths % 10_000).padStart(4, "0")}%`;
};

test("Reliability: every E1 number equals evals/results/e1.json", async ({ page }) => {
  await page.goto("/#/reliability");
  const card = page.locator('[data-eval="E1"]');
  await expect(card.getByRole("heading", { level: 2 })).toContainText(e1.question);
  await expect(card).toContainText(createHash("sha256").update(raw).digest("hex").slice(0, 16));

  // Every row of the measures table: label -> [value, target or "—", met or "—"].
  const met = (value: number, target: number) => (value >= target ? "Met" : "Missed");
  const rows: [string, string, string, string][] = [
    [
      "Exact match with USDA's benefit (to the cent)",
      rate(e1.unweighted.exact_match_rate),
      rate(e1.targets.exact_match_rate),
      met(e1.unweighted.exact_match_rate, e1.targets.exact_match_rate),
    ],
    ["Exact match, weighted to the national caseload", rate(e1.weighted_by_FYWGT.exact_match_rate), "—", "—"],
    [
      "Within $5",
      rate(e1.unweighted.within_5_dollars_rate),
      rate(e1.targets.within_5_dollars_rate),
      met(e1.unweighted.within_5_dollars_rate, e1.targets.within_5_dollars_rate),
    ],
    ["Within $5, weighted to the national caseload", rate(e1.weighted_by_FYWGT.within_5_dollars_rate), "—", "—"],
    ["Households compared", e1.compared.toLocaleString("en-US"), "—", "—"],
  ];
  await expect(card.locator("table.headline").first().locator("tbody tr")).toHaveCount(rows.length);
  for (const [label, value, target, verdict] of rows) {
    await expect(card.locator(`[data-measure="${label}"] td`)).toHaveText([value, target, verdict]);
  }

  const causes = Object.entries(e1.mismatch_causes) as [string, { units: number; share_of_compared: number }][];
  await expect(card.locator("[data-cause]")).toHaveCount(causes.length);
  for (const [cause, v] of causes) {
    await expect(card.locator(`[data-cause="${cause}"] td`)).toHaveText([
      v.units.toLocaleString("en-US"),
      rate(v.share_of_compared),
    ]);
  }

  const coverage = card.getByTestId("e1-coverage");
  for (const [why, n] of Object.entries(e1.excluded) as [string, number][]) {
    await expect(coverage).toContainText(`${why}: ${n.toLocaleString("en-US")}`);
  }
  await expect(coverage).toContainText(`${e1.inconclusive.units.toLocaleString("en-US")} households`);
  await expect(coverage).toContainText(rate(e1.inconclusive.share_of_eligible_population));
  for (const [why, n] of Object.entries(e1.inconclusive.reasons) as [string, number][]) {
    await expect(coverage).toContainText(`${why}: ${n.toLocaleString("en-US")}`);
  }

  await expect(page.getByTestId("floor-exact")).toHaveText(rate(baseline.exact_match_rate));
  await expect(page.getByTestId("floor-within")).toHaveText(rate(baseline.within_5_dollars_rate));
});

test("Reliability: negative results and the raw JSON are on the page", async ({ page }) => {
  await page.goto("/#/reliability");
  await expect(page.getByRole("heading", { name: "Negative results" })).toBeVisible();
  await expect(page.getByText("Missed.").first()).toBeVisible();
  const link = page.locator('[data-eval="E1"]').getByTestId("raw-link");
  await expect(link).toHaveAttribute("href", "/api/evals/files/e1.json");
  const response = await page.request.get("/api/evals/files/e1.json");
  expect(Buffer.from(await response.body()).equals(raw)).toBe(true);
});

test("Reliability: a baseline fault and a refused name are shown, and the other results still are", async ({ page }) => {
  await page.route("**/api/evals", (route) =>
    route.fulfill({
      json: {
        results: [
          {
            file: "evals/results/e 1.json",
            sha256: "a".repeat(64),
            result: { eval: "E9", headline: [{ label: "Rows", value: 3, unit: "count" }] },
            error: null,
            download: "/api/evals/files/e%201.json",
            download_refused: null,
          },
          {
            file: "evals/results/e\\n2.json",
            sha256: "b".repeat(64),
            result: { eval: "E8" },
            error: null,
            download: null,
            download_refused: "the file name has a control character, so no link is offered",
          },
        ],
        baseline: null,
        baseline_error: "evals/baseline.json: not valid JSON: Expecting value",
      },
    }),
  );
  await page.goto("/#/reliability");
  await expect(page.getByTestId("baseline-error")).toContainText("evals/baseline.json: not valid JSON");
  const first = page.locator('[data-eval="E9"]');
  await expect(first.locator('[data-measure="Rows"] td').first()).toHaveText("3");
  await expect(first.getByTestId("raw-link")).toHaveAttribute("href", "/api/evals/files/e%201.json");
  const refused = page.locator('[data-eval="E8"]');
  await expect(refused.getByTestId("raw-link")).toHaveCount(0);
  await expect(refused.getByTestId("download-refused")).toContainText("control character");
});
