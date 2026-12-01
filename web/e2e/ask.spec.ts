import { expect, test, type Page } from "@playwright/test";

// The test server runs with no LLM key (playwright.config.ts), so the real API answers 503.
// Answers from the model are never faked against the real API: the cited-answer tests route a
// stand-in /api/ask response built from the real calculator's lines for the same household.

async function loadCbpp(page: Page) {
  await page.goto("/");
  await page.getByLabel("Start from a demo household").selectOption("cbpp-3person-fy2027");
  await expect(page.getByTestId("allotment")).toHaveText("$673.00 / month");
}

test("without a key, Ask says it is not configured and gives no answer", async ({ page }) => {
  await loadCbpp(page);
  await page.getByLabel("Your question").fill("Why is this benefit $673 and not more?");
  const asked = page.waitForResponse("**/api/ask");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  expect((await asked).status()).toBe(503);

  const box = page.getByTestId("ask-not-configured");
  await expect(box).toContainText("Ask Recount is not available here");
  await expect(box).toContainText("not configured on this deployment");
  await expect(page.getByTestId("ask-answer")).toHaveCount(0);
});

test("a cited answer links each citation to the cited line", async ({ page }) => {
  let sent: Record<string, unknown> | null = null;
  await page.route("**/api/ask", async (route) => {
    sent = route.request().postDataJSON() as Record<string, unknown>;
    const calc = await page.request.post("/api/calc", {
      data: { household: sent.household, options: sent.options },
    });
    const result = (await calc.json()) as {
      lines: Array<{ id: string; excerpt_id: string; label: string; amount_cents: number; rule: string; excerpt: string }>;
    };
    const cite = (id: string) => {
      const line = result.lines.find((l) => l.id === id);
      if (!line) throw new Error(`no ${id} line`);
      return { line_id: line.id, excerpt_id: line.excerpt_id, label: line.label, amount_cents: line.amount_cents, rule: line.rule, excerpt: line.excerpt };
    };
    const shelter = cite("SNAP.SHELTER_DED");
    const net = cite("SNAP.NET_30PCT");
    await route.fulfill({
      json: {
        status: "answered",
        answer:
          `The calculator works out $673.00 a month [${net.line_id} | ${net.excerpt_id}].\n` +
          `Shelter costs above half of income give a deduction of $706.00 [${shelter.line_id} | ${shelter.excerpt_id}].`,
        reason: null,
        citations: [net, shelter],
        tool_calls: 1,
        notice: "Not an eligibility determination and not legal advice.",
      },
    });
  });

  await loadCbpp(page);
  await page.getByLabel("Your question").fill("Why is this benefit $673 and not more?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();

  const answer = page.getByTestId("ask-answer");
  await expect(answer).toContainText("The calculator works out $673.00 a month");
  await expect(answer).toContainText("Not an eligibility determination and not legal advice.");
  // The current household was sent, not a default one.
  expect(sent).not.toBeNull();
  expect((sent as unknown as { household: { unit_size: number; earned_income_cents: number } }).household).toMatchObject({
    unit_size: 3,
    earned_income_cents: 177900,
  });

  const chip = answer.locator('[data-cite="SNAP.SHELTER_DED"]');
  await expect(chip).toHaveText("SNAP.SHELTER_DED · REG-273.9-d-6-ii");
  await chip.click();
  const line = answer.locator('[data-cited="SNAP.SHELTER_DED"]');
  await expect(line).toHaveClass(/active/);
  await expect(line).toContainText("Excess shelter deduction");
  await expect(line).toContainText("−$706.00");
  await expect(line.locator("blockquote")).toContainText("Excess shelter deduction. Monthly shelter expenses in excess of 50 percent");
  await expect(answer.locator('[data-cited="SNAP.NET_30PCT"]')).not.toHaveClass(/active/);
  // The citation link keeps the Calculator page open.
  await expect(page.getByRole("heading", { name: "Calculate a SNAP allotment" })).toBeVisible();
});

test("a declined answer is shown as a decline, with no citations", async ({ page }) => {
  await page.route("**/api/ask", (route) =>
    route.fulfill({
      json: {
        status: "declined",
        answer: "I can't answer without running the calculator, and it was not run for this question.",
        reason: "no_tool_call",
        citations: [],
        tool_calls: 0,
        notice: "Not an eligibility determination and not legal advice.",
      },
    }),
  );
  await loadCbpp(page);
  await page.getByLabel("Your question").fill("Why?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByTestId("ask-declined")).toContainText("I can't answer without running the calculator");
  await expect(page.locator(".cite-chip")).toHaveCount(0);
});

test("editing the household clears an answer about the old one", async ({ page }) => {
  await loadCbpp(page);
  await page.getByLabel("Your question").fill("Why?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByTestId("ask-not-configured")).toBeVisible();
  await page.getByLabel("Earned income", { exact: true }).fill("100");
  await expect(page.getByTestId("ask-not-configured")).toHaveCount(0);
});

test("an answer still in flight never appears under an edited question", async ({ page }) => {
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  await page.route("**/api/ask", async (route) => {
    await held;
    await route.fulfill({
      json: {
        status: "declined",
        answer: "I can't answer without running the calculator, and it was not run for this question.",
        reason: "no_tool_call",
        citations: [],
        tool_calls: 0,
        notice: "Not an eligibility determination and not legal advice.",
      },
    });
  });
  await loadCbpp(page);
  await page.getByLabel("Your question").fill("Why?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await page.getByLabel("Your question").fill("Why not more?");
  await expect(page.getByRole("button", { name: "Ask", exact: true })).toBeEnabled();
  const answered = page.waitForResponse("**/api/ask");
  release();
  await answered;
  await page.waitForTimeout(300); // give React time to show the stale answer, if it would
  await expect(page.getByTestId("ask-declined")).toHaveCount(0);
});

test("a warning about an empty question goes once the question is typed", async ({ page }) => {
  await loadCbpp(page);
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Type a question first.");
  await page.getByLabel("Your question").fill("Why?");
  await expect(page.getByText("Type a question first.")).toHaveCount(0);
});
