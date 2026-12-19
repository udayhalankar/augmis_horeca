import { expect, test, type Page } from "@playwright/test";

async function login(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Work email").fill("browser-owner@example.com");
  await page.getByLabel("Password", { exact: true }).fill("Browser-test-only!2026");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
}

const places = "id,name,kind,cuisines,diet,locality,city,state,pincode,address,lat,lon,hours,cost_for_two,price_band,menu_items,url\n"
  + "E2E-TP1,E2E Bandra Bistro,restaurant,continental,,Bandra West,Mumbai,Maharashtra,400050,Hill Road,19.0544,72.8340,,1200,3,,https://example.com/b1\n"
  + "E2E-TP2,E2E Bandra Beans,cafe,coffee,,Bandra West,Mumbai,Maharashtra,400050,Carter Road,19.0650,72.8230,,600,2,,https://example.com/b2\n";

test("owner makes a territory plan and sees a city's territories on the map", async ({ page }) => {
  test.setTimeout(180000);
  page.on("dialog", (d) => void d.accept());
  await login(page);
  await page.goto("/crm/market-data");
  await page.locator('input[type=file][accept=".csv"]').setInputFiles({ name: "bandra-e2e.csv", mimeType: "text/csv", buffer: Buffer.from(places) });
  await expect(page.getByText(/Done: 2 places saved/)).toBeVisible({ timeout: 60000 });
  await page.goto("/crm/territories");
  await expect(page.getByRole("heading", { name: "Territory planner" })).toBeVisible();
  const nav = page.getByRole("navigation", { name: "Main navigation" });
  await nav.getByRole("button", { name: "Sales / O2C" }).click();
  const planning = nav.getByRole("region", { name: "Planning & Analytics" });
  await expect(planning.getByRole("link", { name: "Market data" })).toBeVisible();
  await expect(planning.getByRole("link", { name: "Territory planner" })).toBeVisible();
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
  const card = page.getByRole("status", { name: /^Territory MUM-/ });
  await expect(card).toContainText(/Bandra/i);
  await expect(card.getByRole("region", { name: /^Places in MUM-/ })).toContainText("E2E Bandra Bistro");
  await card.getByRole("group", { name: "Type of place" }).getByRole("button", { name: /Cafés/ }).click();
  await expect(card.getByRole("region", { name: /^Places in MUM-/ })).not.toContainText("E2E Bandra Bistro");
  await expect(card.getByRole("region", { name: /^Places in MUM-/ })).toContainText("E2E Bandra Beans");
  const download = page.waitForEvent("download");
  await card.getByRole("button", { name: /Download these as CSV/ }).click();
  expect((await download).suggestedFilename()).toMatch(/^territory-MUM-\d+-places\.csv$/);
  await card.getByRole("group", { name: "Type of place" }).getByRole("button", { name: /^All/ }).click();
  await page.waitForTimeout(1000);
  await card.screenshot({ path: "artifacts/territory-places.png" });
  await page.getByRole("searchbox", { name: "Search territories" }).fill("110001");
  await page.getByRole("list", { name: "Matching territories" }).getByRole("button", { name: /DEL-/ }).first().click();
  await expect(page.getByRole("heading", { name: /Delhi: \d+ territories/ })).toBeVisible();
  await expect(page.getByRole("status", { name: /^Territory DEL-/ })).toContainText("110001");
  await page.waitForTimeout(1500);
  await page.screenshot({ path: "artifacts/territories.png", fullPage: true });
});
