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
