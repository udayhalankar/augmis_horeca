import { expect, test, type Page } from "@playwright/test";

test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

async function login(page: Page, role: "owner" | "sales" = "owner") {
  await page.goto("/login");
  await page.getByLabel("Work email").fill(`browser-${role}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill("Browser-test-only!2026");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
}

test("staff phone home shows tiles for the user's work", async ({ page }) => {
  await login(page);
  await page.goto("/m");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  for (const name of [/Approvals/, /My tasks/, /Notifications/, /Scan a barcode/]) {
    await expect(page.getByRole("link", { name }).first()).toBeVisible();
  }
  await page.screenshot({ path: "artifacts/staff-phone-home.png", fullPage: true });
  await page.getByRole("link", { name: /Scan a barcode/ }).first().click();
  await expect(page).toHaveURL(/\/m\/scan$/);
});

test("scan page looks up stock by typed code", async ({ page }) => {
  await login(page);
  await page.goto("/m/scan");
  const box = page.getByRole("textbox").first();
  await box.fill("SKU");
  await box.press("Enter");
  await expect(page.getByRole("region", { name: "Stock for SKU" })).toBeVisible();
  await page.screenshot({ path: "artifacts/staff-phone-scan.png", fullPage: true });
});
