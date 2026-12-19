import { expect, test, type Page } from "@playwright/test";

async function login(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Work email").fill("browser-owner@example.com");
  await page.getByLabel("Password", { exact: true }).fill("Browser-test-only!2026");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
}

const pins = "CircleName,RegionName,DivisionName,OfficeName,Pincode,OfficeType,Delivery,District,StateName,Latitude,Longitude\n"
  + "Tamil Nadu Circle,Chennai Region,Chengalpattu Division,Acharapakkam S.O,603301,PO,Delivery,CHENGALPATTU,TAMIL NADU,12.39,79.8\n";
const run = Date.now().toString(36);   // the test database keeps data between runs
const places = "id,name,kind,cuisines,diet,locality,city,state,pincode,address,lat,lon,hours,cost_for_two,price_band,menu_items,url\n"
  + `E2E-R1-${run},Hotel Lavanya,restaurant,indian,,Acharapakkam,E2E City ${run},Tamil Nadu,603319,"No 150, Cheyyur Road,\nKeelmaruvathur",12.43,79.83,Mo-Su 10:00-22:00,500,2,,https://example.com/a\n`
  + `E2E-R2-${run},Guru Snacks,food-court,,,Acharapakkam,E2E City ${run},Tamil Nadu,,Sothupakkam,12.44,79.82,,500,2,,https://example.com/b\n`;

test("owner uploads pincodes and restaurant files from the market data page", async ({ page }) => {
  await login(page);
  await page.goto("/crm/market-data");
  await expect(page.getByRole("heading", { name: "Market data" })).toBeVisible();
  await page.locator('input[type=file][accept=".xlsx,.csv"]').setInputFiles({ name: "pincodes.csv", mimeType: "text/csv", buffer: Buffer.from(pins) });
  await expect(page.getByText(/Saved 1 post offices/)).toBeVisible({ timeout: 60000 });
  await page.locator('input[type=file][accept=".csv"]').setInputFiles({ name: "restaurants-e2e.csv", mimeType: "text/csv", buffer: Buffer.from(places) });
  await expect(page.getByText(/Done: 2 places saved/)).toBeVisible({ timeout: 60000 });
  const row = page.getByRole("row", { name: new RegExp(`E2E City ${run}`) });
  await expect(row).toContainText("2");
  await page.getByRole("button", { name: "Fill missing pincodes" }).click();
  await expect(page.getByText(/Filled \d+ pincodes from addresses/)).toBeVisible({ timeout: 120000 });
  await page.screenshot({ path: "artifacts/market-data.png", fullPage: true });
});
