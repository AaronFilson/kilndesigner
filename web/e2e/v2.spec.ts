// End-to-end test for Engine v2 (/v2): load a reference kiln, check it, and analyze it.
import { test as base, expect, type Page } from "@playwright/test";

const test = base.extend<{ pageProblems: void }>({
  pageProblems: [
    async ({ page }, use) => {
      const problems: string[] = [];
      page.on("pageerror", (e) => problems.push(`uncaught: ${e.message}`));
      page.on("response", (r) => {
        if (r.status() >= 500) {
          problems.push(`${r.status()} from ${r.url()}`);
        }
      });
      await use();
      expect(problems).toEqual([]);
    },
    { auto: true },
  ],
});

function rowValue(page: Page, scopeSelector: string, label: string) {
  return page
    .locator(scopeSelector)
    .locator("dt")
    .filter({ hasText: new RegExp(`^${label}$`) })
    .locator("+ dd");
}

test("loads a reference kiln, checks it, and analyzes it with Engine v2", async ({ page }) => {
  await page.goto("/v2");
  await expect(page).toHaveURL(/\/reference$/);
  await expect(page.getByRole("heading", { name: "Reference & Library" })).toBeVisible();

  const catalog = page.locator(".catalog-list");
  await expect(catalog.getByRole("button").first()).toBeVisible();

  await page.getByLabel("Category").selectOption("reference");
  await page.getByLabel("Search catalog").fill("fast-fire");
  const fastFireBtn = catalog.getByRole("button", { name: "Olsen fast-fire wood kiln" });
  await expect(fastFireBtn).toBeVisible();

  await fastFireBtn.click();
  await expect(page.locator(".cm-content")).toContainText("Olsen fast-fire wood kiln");
  await expect(
    page.getByRole("heading", { name: "Brick CAD 3D (olsen-fast-fire)" }),
  ).toBeVisible();
  await expect(page.locator(".viewer-3d-frame")).toBeVisible();
  await expect(page.getByRole("button", { name: "2D", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "CAD Sheet" }).click();
  await expect(page.getByAltText("Architectural cut sheet for olsen-fast-fire")).toBeVisible();

  await page.getByRole("button", { name: "Check" }).click();
  await expect(page.getByRole("heading", { name: "Check summary" })).toBeVisible();
  await expect(rowValue(page, ".v2-check-summary", "ID")).toHaveText("fast-fire");
  await expect(rowValue(page, ".v2-check-summary", "Chambers")).toHaveText("chamber");
  await expect(rowValue(page, ".v2-check-summary", "Roofs")).toHaveText("arch");
  await expect(rowValue(page, ".v2-check-summary", "Fuels")).toHaveText("wood");
  await expect(page.getByRole("alert")).toHaveCount(0);

  await page.getByRole("button", { name: "Analyze", exact: true }).click();
  const report = page.locator(".v2-report");
  await expect(report).toBeVisible();
  await expect(report.getByRole("heading", { name: "Olsen fast-fire wood kiln" })).toBeVisible();
  await expect(rowValue(page, ".v2-report", "Cold state")).toHaveText("stands");
  await expect(rowValue(page, ".v2-report", "Hot state")).toHaveText("stands");
  await expect(rowValue(page, ".v2-report", "Volume")).toContainText("m³");
  await expect(rowValue(page, ".v2-report", "Target temperature")).toContainText("°C");

  // No-flags mode: no error or warning badges
  await expect(page.locator(".error")).toHaveCount(0);
  await expect(page.locator(".warning")).toHaveCount(0);
  await expect(page.locator(".problems")).toHaveCount(0);
  await expect(page.locator(".level")).toHaveCount(0);
  await expect(page.getByRole("alert")).toHaveCount(0);
});
