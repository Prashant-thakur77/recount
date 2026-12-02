import { expect, test } from "@playwright/test";

test("CBPP household: $673.00 with a cited shelter line", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Calculate a SNAP allotment" })).toBeVisible();

  await page.getByLabel("Start from a demo household").selectOption("cbpp-3person-fy2027");

  await expect(page.getByTestId("allotment")).toHaveText("$673.00 / month");
  const shelter = page.locator('[data-line="SNAP.SHELTER_DED"]');
  await expect(shelter).toContainText("Excess shelter deduction");
  await expect(shelter).toContainText("−$706.00");
  await expect(shelter).toContainText("costs $1,283.00 - half of income $577.00 = $706.00; under the cap");

  await shelter.getByText("7 CFR 273.9(d)(6)(ii)").click();
  await expect(shelter.locator("blockquote")).toContainText("Excess shelter deduction. Monthly shelter expenses in excess of 50 percent");
});

test("keyboard only: fill the form and calculate", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("People in the household").fill("1");
  await page.getByLabel("Unearned income").fill("1200");
  await page.getByLabel("Countable assets").fill("0");
  await page.getByLabel("Unearned income").focus();
  await page.keyboard.press("Enter");
  // $306 - 30% x $983 rounded up ($295) = $11, raised to the $25 minimum for one person.
  await expect(page.getByTestId("allotment")).toHaveText("$25.00 / month");
  await expect(page.locator('[data-line="SNAP.MINIMUM_BENEFIT"]')).toContainText("$14.00");
});

test("an unknown that the federal formula cannot settle is shown, never guessed", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("People in the household").fill("2");
  await page.getByLabel("Countable assets").fill("");
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(page.getByText("Cannot be settled by the federal formula")).toBeVisible();
  await expect(page.getByTestId("allotment")).toHaveText("No amount");
});

test("the alternative rounding note keeps its percentage", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Start from a demo household").selectOption("cbpp-3person-fy2027");
  await expect(page.getByTestId("allotment")).toHaveText("$673.00 / month");
  await page.getByLabel("Rounding of 30% of net income").selectOption("round_allotment_down");
  await page.getByRole("button", { name: "Calculate" }).click();
  const line = page.locator('[data-line="SNAP.NET_30PCT"]');
  await expect(line).toContainText("30% of net income is not rounded");
  await expect(page.getByTestId("allotment")).toHaveText("$673.00 / month");
});

test("a failed calculation clears the old result", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Start from a demo household").selectOption("cbpp-3person-fy2027");
  await expect(page.getByTestId("allotment")).toHaveText("$673.00 / month");
  await page.getByLabel("Earned income", { exact: true }).fill("abc");
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(page.getByRole("alert")).toContainText("Earned income");
  await expect(page.getByTestId("allotment")).toHaveCount(0);
});

test("an ineligible result also lists what is unknown", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("People in the household").fill("1");
  await page.getByLabel("Unearned income").fill("3000");
  await page.getByLabel("Countable assets").fill("");
  await page.getByLabel(/Categorically eligible/).selectOption("no");
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(page.getByText("Not eligible")).toBeVisible();
  await expect(page.getByText(/gross income above the 130% limit/)).toBeVisible();
  await expect(page.getByText(/assets unknown/)).toBeVisible();
});

test("a misplaced thousands separator is an error, never another amount", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Earned income", { exact: true }).fill("1,50");
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(page.getByRole("alert")).toContainText("Earned income");
  await expect(page.getByTestId("allotment")).toHaveCount(0);
});

test("grouped thousands and a dollar sign are read as typed", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("People in the household").fill("1");
  await page.getByLabel("Unearned income").fill(" $1,200.00 ");
  await page.getByLabel("Countable assets").fill("0");
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(page.getByTestId("allotment")).toHaveText("$25.00 / month");
});

test("editing a household clears the result worked out for the old inputs", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Start from a demo household").selectOption("cbpp-3person-fy2027");
  await expect(page.getByTestId("allotment")).toHaveText("$673.00 / month");
  await page.getByLabel("Earned income", { exact: true }).fill("100");
  await expect(page.getByTestId("allotment")).toHaveCount(0);
});

test("a calculation still in flight never appears beside edited inputs", async ({ page }) => {
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  await page.route("**/api/calc", async (route) => {
    await held;
    await route.continue();
  });
  await page.goto("/");
  await page.getByLabel("Start from a demo household").selectOption("cbpp-3person-fy2027");
  await page.getByLabel("Earned income", { exact: true }).fill("100");
  await expect(page.getByRole("button", { name: "Calculate" })).toBeEnabled();

  const answered = page.waitForResponse("**/api/calc");
  release();
  await answered;
  await page.waitForTimeout(300); // give React time to show the stale answer, if it would
  await expect(page.getByTestId("allotment")).toHaveCount(0);
});

test("a demo household's special facts and State options are sent, not replaced by defaults", async ({ page }) => {
  await page.route("**/api/demo/fixtures", async (route) => {
    const response = await route.fetch();
    const fixtures = await response.json();
    const base = fixtures[0];
    const special = {
      ...base,
      id: "special-facts",
      title: "Household with special facts",
      household: { ...base.household, fiscal_year: 2026, program: "mfip", utilities: "state_sua", initial_month: true },
      options: { ...base.options, income_rounding: "state_tanf_procedure" },
    };
    await route.fulfill({ response, json: [...fixtures, special] });
  });
  await page.goto("/");
  const sent = page.waitForRequest("**/api/calc");
  await page.getByLabel("Start from a demo household").selectOption("special-facts");
  const body = (await sent).postDataJSON();
  expect(body.household).toMatchObject({ fiscal_year: 2026, program: "mfip", utilities: "state_sua", initial_month: true });
  expect(body.options).toMatchObject({ income_rounding: "state_tanf_procedure" });

  await expect(page.getByText("Cannot be settled by the federal formula")).toBeVisible();
  await expect(page.locator(".reasons")).toContainText("Minnesota Family Investment Program");
  await expect(page.locator(".reasons")).toContainText("no parameter file for fiscal year 2026");
  await expect(page.getByLabel("Program")).toHaveValue("mfip");
  await expect(page.getByLabel("Utility costs")).toHaveValue("state_sua");
  await expect(page.getByLabel(/initial month/i)).toBeChecked();
  await expect(page.getByLabel("Rounding of income")).toHaveValue("state_tanf_procedure");
  await expect(page.getByText(/Fiscal year 2026/)).toBeVisible();
});

test("a failed demo load stays on screen after an edit and can be retried", async ({ page }) => {
  let fail = true;
  await page.route("**/api/demo/fixtures", async (route) => {
    if (fail) await route.fulfill({ status: 503, body: "unavailable" });
    else await route.continue();
  });
  await page.goto("/");
  const problem = page.getByText(/Could not load demo households/);
  await expect(problem).toBeVisible();
  await page.getByLabel("Earned income", { exact: true }).fill("100");
  await expect(problem).toBeVisible();

  fail = false;
  await page.getByRole("button", { name: "Load demo households again" }).click();
  await expect(problem).toHaveCount(0);
  await page.getByLabel("Start from a demo household").selectOption("cbpp-3person-fy2027");
  await expect(page.getByTestId("allotment")).toHaveText("$673.00 / month");
});

test("a homeless household claims its shelter costs only once they are verified", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("People in the household").fill("1");
  await page.getByLabel("Earned income", { exact: true }).fill("800");
  await page.getByLabel("Shelter costs", { exact: true }).fill("600");
  await page.getByLabel("Countable assets").fill("0");
  await expect(page.getByLabel("Shelter costs are verified")).toHaveCount(0);
  await page.getByLabel("Homeless household taking the homeless shelter deduction").check();

  // Not verified: the homeless shelter deduction stays ($240), and the higher amount is a note.
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(page.getByTestId("allotment")).toHaveText("$240.00 / month");
  await expect(page.getByTestId("if-verified")).toContainText("$295.00 / month");
  const option = page.locator('[data-line="SNAP.HOMELESS_ACTUAL_COSTS_OPTION"]');
  await expect(option).toContainText("shelter costs not verified");
  await option.getByText("7 CFR 273.9(d)(6)(i)").click();
  await expect(option.locator("blockquote")).toContainText("if actual costs are higher and verified");

  // Verified: actual costs give $295 ($389 excess shelter deduction, net income $34).
  await page.getByLabel("Shelter costs are verified").check();
  await page.getByRole("button", { name: "Calculate" }).click();
  await expect(page.getByTestId("allotment")).toHaveText("$295.00 / month");
  await expect(page.getByTestId("if-verified")).toHaveCount(0);
  await expect(option).toContainText("actual costs used");
  await expect(page.locator('[data-line="SNAP.SHELTER_DED"]')).toContainText("−$389.00");

  await page.getByLabel("Homeless household taking the homeless shelter deduction").uncheck();
  await expect(page.getByLabel("Shelter costs are verified")).toHaveCount(0);
});
