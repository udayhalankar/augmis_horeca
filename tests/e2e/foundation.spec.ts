import { expect, test, type Page } from "@playwright/test";

async function login(page: Page, role: "owner" | "sales" = "owner") {
  await page.goto("/login");
  await page.getByLabel("Work email").fill(`browser-${role}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill("Browser-test-only!2026");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByRole("heading", { name: /Welcome,/ })).toBeVisible();
}

test("protected workspace redirects to login", async ({ page }) => {
  await page.goto("/dashboard");
  await expect(page).toHaveURL(/\/login$/);
});

test("login uses HTTP-only cookies, refresh rotates, and signout removes access", async ({ page, context }) => {
  await login(page);
  const cookies = await context.cookies();
  expect(cookies.find((cookie) => cookie.name === "nx_refresh")?.httpOnly).toBe(true);
  expect(cookies.find((cookie) => cookie.name === "nx_access")?.httpOnly).toBe(true);
  expect(await page.evaluate(() => Object.keys(localStorage))).not.toContain("access_token");
  const refreshed = await page.evaluate(async () => { const result = await fetch("/api/auth/refresh", { method: "POST" }); return { status: result.status, data: await result.json() }; });
  expect(refreshed.status).toBe(200);
  expect(refreshed.data.access_token).toBeUndefined();
  const updated = await context.cookies();
  expect(updated.find((cookie) => cookie.name === "nx_refresh")?.value).not.toBe(cookies.find((cookie) => cookie.name === "nx_refresh")?.value);
  await page.getByRole('button',{name:/^Account menu/}).click();await page.getByRole('menuitem',{name:'Sign out',exact:true}).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.goto("/dashboard");
  await expect(page).toHaveURL(/\/login$/);
});

test("sales role has limited navigation and direct finance access is denied", async ({ page }) => {
  await login(page, "sales");
  const nav = page.getByRole("navigation", { name: "Main navigation" });
  await nav.getByRole("button", { name: "Sales / O2C", exact: true }).click();
  await expect(nav.getByRole("link", { name: "Sales CRM" })).toBeVisible();
  await expect(nav.getByRole("link", { name: "Finance", exact: true })).toHaveCount(0);
  await expect(nav.getByRole("link", { name: "Users", exact: true })).toHaveCount(0);
  await page.goto("/modules/finance");
  await expect(page.getByText("You do not have permission to access this module.", { exact: true })).toBeVisible();
});

test("cross-origin browser mutation is rejected", async ({ request }) => {
  const result = await request.post("/api/auth/login", { headers: { Origin: "https://another.example" }, data: { email: "browser-owner@example.com", password: "Browser-test-only!2026" } });
  expect(result.status()).toBe(403);
});

test("offline work survives reload and synchronizes once when connected", async ({ page, context }) => {
  await login(page, "sales");
  const text = `Offline browser check ${Date.now()}`;
  await page.waitForTimeout(500);
  await context.setOffline(true);
  await page.getByLabel("New note").fill(text);
  await page.getByRole("button", { name: "Save note", exact: true }).click();
  await expect(page.getByText("1 awaiting sync", { exact: true })).toBeVisible();
  await context.setOffline(false);
  await page.reload();
  await expect(page.getByText(text, { exact: true })).toHaveCount(1);
  await expect(page.getByText("0 awaiting sync", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Sync now", exact: true }).click();
  await expect(page.getByText(text, { exact: true })).toHaveCount(1);
});

test("mobile browser shell exposes navigation", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await login(page, "sales");
  await expect(page.getByRole("navigation", { name: "Quick navigation" })).toBeVisible();
  await page.getByRole("button", { name: "Toggle navigation" }).click();
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("button", { name: "Sales / O2C", exact: true }).click();
  await expect(page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Sales CRM" })).toBeVisible();
});

test("owner workspace renders without browser errors", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await login(page);
  await expect(page.getByRole("heading", { name: "Business modules", exact: true })).toBeVisible();
  await page.screenshot({ path: "artifacts/step1-desktop.png", fullPage: true, animations: "disabled" });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByRole("navigation", { name: "Main navigation" })).not.toBeInViewport();
  await page.screenshot({ path: "artifacts/step1-mobile-browser.png", fullPage: true, animations: "disabled" });
  expect(errors).toEqual([]);
});
