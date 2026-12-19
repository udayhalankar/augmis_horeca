import { expect, test, type Page } from "@playwright/test";

async function login(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Work email").fill("browser-owner@example.com");
  await page.getByLabel("Password", { exact: true }).fill("Browser-test-only!2026");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
}

test("owner makes a territory plan and sees a city's territories on the map", async ({ page }) => {
  test.setTimeout(180000);
  page.on("dialog", (d) => void d.accept());
  await login(page);
  await page.goto("/crm/territories");
  await expect(page.getByRole("heading", { name: "Territory planner" })).toBeVisible();
  await expect(page.getByRole("row", { name: /Mumbai A/ })).toBeVisible();
  await page.getByRole("button", { name: /Make (a new|territory) plan/ }).click();
  await expect(page.getByText(/territories proposed in \d+ cities/)).toBeVisible({ timeout: 120000 });
  await page.getByRole("button", { name: "Mumbai", exact: true }).click();
  await expect(page.getByRole("heading", { name: /Mumbai: \d+ territories/ })).toBeVisible();
  const table = page.getByRole("region", { name: "Mumbai territories" });
  await expect(table.getByRole("button", { name: "MUM-01" })).toBeVisible();
  const map = page.frameLocator('iframe[title="Map of Mumbai territories"]');
  await expect(map.locator("#notice")).toContainText(/\d+ pincodes/, { timeout: 30000 });
  await table.getByRole("button", { name: "MUM-02" }).click();
  await expect(table.getByRole("row", { name: /MUM-02/ })).toHaveClass(/is-selected/);
  await expect(page.getByRole("status", { name: "Territory MUM-02" })).toContainText("Pincodes");
  await page.getByRole("searchbox", { name: "Search territories" }).fill("Bandra");
  await page.getByRole("list", { name: "Matching territories" }).getByRole("button").first().click();
  await expect(page.getByRole("status", { name: /^Territory MUM-/ })).toContainText(/Bandra/i);
  await page.getByRole("searchbox", { name: "Search territories" }).fill("110001");
  await page.getByRole("list", { name: "Matching territories" }).getByRole("button", { name: /DEL-/ }).first().click();
  await expect(page.getByRole("heading", { name: /Delhi: \d+ territories/ })).toBeVisible();
  await expect(page.getByRole("status", { name: /^Territory DEL-/ })).toContainText("110001");
  await page.waitForTimeout(1500);
  await page.screenshot({ path: "artifacts/territories.png", fullPage: true });
});
