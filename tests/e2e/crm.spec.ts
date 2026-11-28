import { expect, test, type Page } from "@playwright/test";
const origin = "http://127.0.0.1:3005";
async function login(page: Page, role = "owner") {
  await page.goto("/login"); await page.getByLabel("Work email").fill(`browser-${role}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill("Browser-test-only!2026");
  await page.getByRole("button", { name: "Sign in", exact: true }).click(); await expect(page).toHaveURL(/\/dashboard$/);
}
async function post(page: Page, path: string, data: unknown) {
  const response = await page.request.post(`/api/${path}`, { headers: { Origin: origin }, data });
  expect(response.status(), await response.text()).toBe(200); return response.json();
}
async function tab(page: Page, name: string) { await page.getByRole("navigation", { name: "CRM navigation" }).getByRole("tab", { name, exact: true }).click(); }

test("CRM captures a prospect and creates its opportunity through the browser", async ({ page }) => {
  test.setTimeout(60000); await login(page); await page.goto("/crm");
  await expect(page.getByRole("heading", { name: "CRM manager dashboard" })).toBeVisible();
  await tab(page, "Prospect directory"); await page.getByRole("button", { name: "+ Add record", exact: true }).click();
  const name = `Browser CRM Restaurant ${Date.now()}`;
  await page.getByLabel("Name", { exact: true }).fill(name); await page.getByLabel("Phone", { exact: true }).fill(`9${Date.now()}`);
  await page.getByLabel("Interest", { exact: true }).selectOption("high"); await page.getByLabel("Monthly potential", { exact: true }).fill("100000");
  await page.getByRole("button", { name: "Save CRM record", exact: true }).click();
  await expect(page.getByText("CRM record saved.", { exact: true })).toBeVisible();
  await expect(page.getByText("Prospect score", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Create opportunity", exact: true }).click();
  await page.getByLabel("Title", { exact: true }).fill(`${name} monthly supplies`);
  await page.getByLabel("Expected value", { exact: true }).fill("25000");
  await page.getByRole("button", { name: "Save CRM record", exact: true }).click();
  await expect(page.getByText("CRM record saved.", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Back to list", exact: true }).click();
  await expect(page.getByRole("row").filter({ hasText: `${name} monthly supplies` })).toBeVisible();
});

test("CSV import previews row errors and skips duplicate directory entries", async ({ page }) => {
  test.setTimeout(60000); await login(page); await page.goto("/crm"); await tab(page, "CSV import");
  const stamp = Date.now();
  await page.getByLabel("Directory CSV", { exact: true }).setInputFiles({ name: "restaurants.csv", mimeType: "text/csv", buffer: Buffer.from(`name,phone,classification\nImport Restaurant ${stamp},${stamp},restaurant\nRepeated ${stamp},${stamp},cafe\nInvalid ${stamp},,unknown\n`) });
  await expect(page.getByRole("cell", { name: "Ready", exact: true })).toHaveCount(2);
  await expect(page.getByRole("cell").filter({ hasText: "classification:" })).toBeVisible();
  await page.getByRole("button", { name: "Import valid prospects", exact: true }).click();
  await expect(page.getByText("Imported 1 prospects; skipped 1 duplicates detected during import.", { exact: true })).toBeVisible();
});

test("GPS field workflow queues notes offline, synchronizes and records the visit outcome", async ({ page, context }) => {
  test.setTimeout(90000); await context.grantPermissions(["geolocation"]); await context.setGeolocation({ latitude: 12.9716, longitude: 77.5946, accuracy: 8 });
  await login(page);
  // A unique project-test executive keeps daily attendance independent of reruns.
  const stamp = Date.now(); const email = `crm-field-${stamp}@example.com`;
  const roles = await (await page.request.get("/api/admin/roles")).json() as { id: string; code: string }[];
  const role = roles.find((r) => r.code === "sales_executive")!;
  const created = await post(page, "admin/users", { email, full_name: `CRM Executive ${stamp}`, password: "Browser-test-only!2026", is_active: true, role_ids: [role.id] });
  const executiveId = created.id;
  const lead = await post(page, "crm/prospects", { name: `GPS Restaurant ${stamp}`, executive_id: executiveId, latitude: 12.9716, longitude: 77.5946 });
  const day = await (await page.request.get("/api/crm/field-state")).json();
  const plan = await post(page, "crm/work-plans", { executive_id: executiveId, prospect_id: lead.id, title: `GPS route ${stamp}`, kind: "visit", work_date: day.today, route_sequence: 1 });
  await page.getByRole('button',{name:/^Account menu/}).click();await page.getByRole('menuitem',{name:'Sign out',exact:true}).click();
  await page.getByLabel("Work email").fill(email); await page.getByLabel("Password", { exact: true }).fill("Browser-test-only!2026");
  await page.getByRole("button", { name: "Sign in", exact: true }).click(); await expect(page).toHaveURL(/\/dashboard$/);
  await page.goto("/crm"); await tab(page, "My field day");
  await page.getByRole("button", { name: "Start Day", exact: true }).click();
  await expect(page.getByRole("button", { name: "End Day", exact: true })).toBeEnabled();
  await page.getByRole("button", { name: "Use route stop 1", exact: true }).click();
  await page.getByRole("button", { name: "GPS check-in", exact: true }).click();
  await expect(page.getByRole("heading", { name: /Visit in progress/ })).toBeVisible();
  await context.setOffline(true);
  await page.getByLabel("Visit notes", { exact: true }).fill("Discussed the monthly restaurant supply requirement.");
  await page.getByRole("button", { name: "Save notes on device", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Pending visit notes (1)", exact: true })).toBeVisible();
  await context.setOffline(false); await page.getByRole("button", { name: "Synchronize notes", exact: true }).click();
  await expect(page.getByText("Visit notes synchronized.", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: /Pending visit notes/ })).toHaveCount(0);
  await page.getByLabel("Visit outcome", { exact: true }).selectOption("interested"); await page.getByLabel("Next action", { exact: true }).fill("Prepare an opportunity");
  await page.getByRole("button", { name: "Finish visit", exact: true }).click();
  await expect(page.getByRole("heading", { name: /Visit in progress/ })).toHaveCount(0);
  await page.getByRole("button", { name: "End Day", exact: true }).click();
  await expect(page.getByText("Day ended.", { exact: true })).toBeVisible();
  expect((await (await page.request.get(`/api/crm/work-plans/${plan.id}`)).json()).values.status).toBe("completed");
  await tab(page, "Customer visits"); await expect(page.getByRole("row").filter({ hasText: `GPS Restaurant ${stamp}` })).toBeVisible();
  await tab(page, "Prospect directory"); await page.getByRole("row").filter({ hasText: `GPS Restaurant ${stamp}` }).getByRole("button", { name: "Open", exact: true }).click();
  await page.getByRole("button", { name: "Create opportunity", exact: true }).click();
  await page.getByLabel("Title", { exact: true }).fill(`Executive opportunity ${stamp}`); await page.getByLabel("Expected value", { exact: true }).fill("15000");
  await page.getByRole("button", { name: "Save CRM record", exact: true }).click(); await expect(page.getByText("CRM record saved.", { exact: true })).toBeVisible();
});

test("sales executive sees scoped CRM controls and manager policy is protected", async ({ page }) => {
  await login(page, "sales"); await page.goto("/crm");
  await expect(page.getByRole("heading", { name: "My sales workspace" })).toBeVisible();
  const nav = page.getByRole("navigation", { name: "CRM navigation" });
  await expect(nav.getByRole("tab", { name: "CSV import", exact: true })).toHaveCount(0);
  await expect(nav.getByRole("tab", { name: "Visit settings", exact: true })).toHaveCount(0);
  await tab(page, "Targets"); await expect(page.getByRole("button", { name: "+ Add record", exact: true })).toHaveCount(0);
  const denied = await page.request.put("/api/crm/policy", { headers: { Origin: origin }, data: {} }); expect(denied.status()).toBe(403);
});

test("expense receipts remain protected and another manager reviews a submitted claim", async ({ page }) => {
  test.setTimeout(60000); await login(page, "sales"); await page.goto("/crm"); await tab(page, "Sales expenses");
  await page.getByRole("button", { name: "+ Add record", exact: true }).click();
  const state = await (await page.request.get("/api/crm/field-state")).json(); const description = `CRM taxi claim ${Date.now()}`;
  await page.getByLabel("Expense date", { exact: true }).fill(state.today);
  await page.getByLabel("Amount", { exact: true }).fill("175.50"); await page.getByLabel("Description", { exact: true }).fill(description);
  await page.getByRole("button", { name: "Save CRM record", exact: true }).click(); await expect(page.getByText("CRM record saved.", { exact: true })).toBeVisible();
  await page.getByLabel("Attach receipt", { exact: true }).setInputFiles({ name: "taxi.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4 test receipt") });
  await expect(page.getByRole("link", { name: "taxi.pdf", exact: true })).toBeVisible();
  const receiptUrl = await page.getByRole("link", { name: "taxi.pdf", exact: true }).getAttribute("href");
  expect((await page.request.get(receiptUrl!)).headers()["content-type"]).toContain("application/pdf");
  await page.getByRole("button", { name: "Submit expense", exact: true }).click(); await page.getByRole("button", { name: "Confirm submit", exact: true }).click();
  await expect(page.locator(".crm-facts dd").filter({ hasText: /^submitted$/ })).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve expense", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Close dialog", exact: true }).click(); await page.getByRole('button',{name:/^Account menu/}).click();await page.getByRole('menuitem',{name:'Sign out',exact:true}).click(); await login(page); await page.goto("/crm"); await tab(page, "Sales expenses");
  await page.getByLabel("Search CRM records", { exact: true }).fill(description); await page.getByRole("button", { name: "Search", exact: true }).click();
  await page.getByRole("row").filter({ hasText: description }).getByRole("button", { name: "Open", exact: true }).click();
  await page.getByRole("button", { name: "Approve expense", exact: true }).click(); await page.getByRole("button", { name: "Confirm approve", exact: true }).click();
  await expect(page.locator(".crm-facts dd").filter({ hasText: /^approved$/ })).toBeVisible();
});

test("CRM field controls fit a mobile browser", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 }); await login(page, "sales"); await page.goto("/crm");
  await expect(page.getByRole("navigation", { name: "CRM navigation" }).getByRole("tab", { name: "Prospect directory", exact: true })).toBeVisible();
  await tab(page, "My field day"); await expect(page.getByRole("button", { name: "Start Day", exact: true })).toBeVisible();
  const width = await page.evaluate(() => ({ page: document.documentElement.scrollWidth, viewport: window.innerWidth }));
  expect(width.page).toBeLessThanOrEqual(width.viewport);
  await page.screenshot({ path: "artifacts/crm-mobile-browser.png", fullPage: true });
});



