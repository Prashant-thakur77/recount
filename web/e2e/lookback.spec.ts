import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";

import { expect, test } from "@playwright/test";

// The page must show exactly what the published run says.
const published = readFileSync(new URL("../../evidence/runs/A-001/lookback.json", import.meta.url));
const summary = JSON.parse(published.toString("utf-8"));
// The run both API answers name: a mocked household page from the same run carries it too.
const run = createHash("sha256").update(published).digest("hex");

const dollars = (cents: number) =>
  `$${Math.trunc(cents / 100).toLocaleString("en-US")}.${String(cents % 100).padStart(2, "0")}`;

test("Who else: the totals equal lookback.json", async ({ page }) => {
  await page.goto("/#/who-else");
  await expect(page.getByRole("heading", { name: "Who else did the same bug under-pay?" })).toBeVisible();
  await expect(page.getByTestId("integrity")).toContainText("Checked on load");
  if (summary.stage === "preview") {
    await expect(page.getByTestId("preview")).toContainText("nothing here is proposed");
    // A preview never labels an amount as proposed.
    await expect(page.getByTestId("remedy-column")).toHaveText("Would be proposed (preview)");
  } else {
    await expect(page.getByTestId("remedy-column")).toHaveText("Proposed");
  }
  await expect(page.getByTestId("other-households")).toHaveText(
    summary.other_households.households_underpaid.toLocaleString("en-US"),
  );
  await expect(page.getByTestId("other-total")).toHaveText(dollars(summary.other_households.remedy_total_cents));
  await expect(page.getByTestId("appellant-total")).toHaveText(dollars(summary.appellant.remedy_total_cents));
  await expect(page.getByTestId("adverse")).toHaveText("0");
  await expect(page.getByTestId("refusals")).toHaveText(String(summary.envelope_refusals));
  // Everything sent to a person: over-paid, inconclusive and costs to verify.
  const queued =
    summary.caseworker_queue_rows + (summary.classes.INCONCLUSIVE ?? 0) + (summary.verification_queue_rows ?? 0);
  await expect(page.getByTestId("queued")).toHaveText(queued.toLocaleString("en-US"));
  await expect(page.locator("caption")).toContainText(`of ${summary.households_underpaid.toLocaleString("en-US")}`);
});

test("Who else: keyboard paging through the households", async ({ page }) => {
  await page.goto("/#/who-else");
  const caption = page.locator("caption");
  await expect(caption).toContainText("Showing 1 to 50");
  await page.getByRole("button", { name: "Next" }).focus();
  await page.keyboard.press("Enter");
  await expect(caption).toContainText("Showing 51 to 100");
});

test("Caseworker queue: cases are listed with no action button", async ({ page }) => {
  await page.goto("/#/caseworker");
  const queue = page.getByTestId("queue");
  await expect(queue.getByRole("heading", { name: "Caseworker queue" })).toBeVisible();
  await expect(page.getByTestId("queue-action")).toContainText("a person reviews each case and decides");
  await expect(queue.getByRole("heading", { name: /^Over-paid \(\d+\)$/ })).toBeVisible();
  const inconclusive = summary.classes.INCONCLUSIVE ?? 0;
  await expect(queue.getByRole("heading", { name: `Inconclusive (${inconclusive})` })).toBeVisible();
  await expect(queue.getByRole("heading", { name: `Engines disagree (${summary.disagreement_rows})` })).toBeVisible();
  await expect(page.getByTestId("queue-error")).toHaveCount(0);
  await expect(queue.getByRole("button")).toHaveCount(0);
  await expect(queue.locator("form, input")).toHaveCount(0);
});

test("the navigation reaches every page and the skip link keeps the page", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Who else" }).click();
  await expect(page.getByRole("link", { name: "Who else" })).toHaveAttribute("aria-current", "page");
  await page.getByRole("link", { name: "Skip to content" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Who else did the same bug under-pay?" })).toBeVisible();
  await page.getByRole("link", { name: "Calculator" }).click();
  await expect(page.getByRole("heading", { name: "Calculate a SNAP allotment" })).toBeVisible();
});

test("Who else: every month is shown, gaps and differing amounts included", async ({ page }) => {
  const months = [
    { month: "2023-10", issued_cents: 1000, correct_cents: 1100, remedy_cents: 100 },
    { month: "2023-11", issued_cents: 1000, correct_cents: 1100, remedy_cents: 100 },
    { month: "2024-06", issued_cents: 1000, correct_cents: 1300, remedy_cents: 300 },
  ];
  await page.route("**/api/lookbacks/A-001/households*", (route) =>
    route.fulfill({
      json: {
        total: 1,
        offset: 0,
        limit: 50,
        checks: { remedies_csv_sha256: true, totals_equal_summary: true },
        error: null,
        run,
        items: [{ unit_id: "U-GAP", appellant: false, months, remedy_cents: 500 }],
      },
    }),
  );
  await page.goto("/#/who-else");
  const row = page.locator('[data-unit="U-GAP"]');
  await expect(row).toContainText("3: Oct 2023 to Nov 2023, Jun 2024");
  await row.getByText("Differs by month").click();
  await expect(row).toContainText("Jun 2024: $3.00");
  await expect(row).toContainText("Oct 2023: $1.00");
});

test("Who else: households stay visible with a neutral label when the summary fails", async ({ page }) => {
  await page.route(/\/api\/lookbacks\/A-001$/, (route) => route.fulfill({ status: 500, body: "boom" }));
  await page.goto("/#/who-else");
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page.getByTestId("remedy-column")).toHaveText("Remedy (stage not known)");
  await expect(page.getByTestId("integrity")).toContainText("Checked on load"); // the page's own checks
  await expect(page.locator("caption")).toContainText("Showing 1 to");
});

test("Who else: without the summary, a household page that fails its checks says so", async ({ page }) => {
  await page.route(/\/api\/lookbacks\/A-001$/, (route) => route.fulfill({ status: 500, body: "boom" }));
  await page.route("**/api/lookbacks/A-001/households*", (route) =>
    route.fulfill({
      json: {
        total: 1,
        offset: 0,
        limit: 50,
        checks: { remedies_csv_sha256: false, totals_equal_summary: true },
        error: null,
        run: "e".repeat(64),
        items: [{ unit_id: "U-ALTERED", appellant: false, months: [], remedy_cents: 999999 }],
      },
    }),
  );
  await page.goto("/#/who-else");
  await expect(page.getByTestId("integrity")).toContainText("Do not rely on them");
  await expect(page.getByTestId("integrity")).toContainText("the remedies file hash differs");
});

test("Who else: a household page from another version of the run is not certified", async ({ page }) => {
  await page.route("**/api/lookbacks/A-001/households*", (route) =>
    route.fulfill({
      json: {
        total: 1,
        offset: 0,
        limit: 50,
        checks: { remedies_csv_sha256: true, totals_equal_summary: true },
        error: null,
        run: "f".repeat(64), // a run replaced between the two requests
        items: [{ unit_id: "U-NEW", appellant: false, months: [], remedy_cents: 0 }],
      },
    }),
  );
  await page.goto("/#/who-else");
  await expect(page.locator('[data-unit="U-NEW"]')).toBeVisible();
  const integrity = page.getByTestId("integrity");
  await expect(integrity).toHaveAttribute("role", "alert");
  await expect(integrity).toContainText("different versions of the run");
  await expect(integrity).not.toContainText("Checked on load");
});

test("Caseworker queue: a disagreement without engine outcomes is an error, not a crash", async ({ page }) => {
  await page.route("**/api/lookbacks/A-001/queue", (route) =>
    route.fulfill({
      json: {
        overpaid: [],
        inconclusive: [],
        disagreements: [{ record: "U7/2024-02", issued_cents: 100 }],
        needs_verification: [],
        action: "No action is available here.",
        error: null,
      },
    }),
  );
  await page.goto("/#/caseworker");
  const queue = page.getByTestId("queue");
  await expect(queue.getByRole("heading", { name: "Caseworker queue" })).toBeVisible();
  await expect(queue.getByRole("row", { name: /U7\/2024-02/ })).toContainText("missing");
  await expect(page.getByTestId("queue-error")).toContainText("missing an engine outcome");
});

test("Who else: figures are not certified when the households fail to load", async ({ page }) => {
  await page.route("**/api/lookbacks/A-001/households*", (route) =>
    route.fulfill({ status: 500, json: { detail: "A-001: lookback.json is damaged" } }),
  );
  await page.goto("/#/who-else");
  const integrity = page.getByTestId("integrity");
  await expect(integrity).toHaveAttribute("role", "alert");
  await expect(integrity).toContainText("the households could not be loaded");
  await expect(integrity).not.toContainText("Checked on load");
});
