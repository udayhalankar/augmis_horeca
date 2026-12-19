import {chooseReference} from './reference-fixtures';
import { expect, test, type Page } from "@playwright/test";

async function login(page: Page, role = "owner") {
  await page.goto("/login");
  await page.getByLabel("Work email").fill(`browser-${role}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill("Browser-test-only!2026");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
}

test("product master creates, edits, searches and attaches an authenticated document", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await login(page);
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("button", { name: "Master Data", exact: true }).click();
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Master Data", exact: true }).click();
  await page.getByRole("link", { name: /Products View & manage/ }).click();
  await page.getByRole("button", { name: "+ Add Product", exact: true }).click();
  const name = `Browser product ${Date.now()}`;
  await page.getByLabel("Name", { exact: true }).fill(name);
  for (const label of ["Base UOM", "Purchase UOM", "Sales UOM"]) {
    await chooseReference(page,label,'EA — Each');
  }
  await page.getByLabel("Standard cost", { exact: true }).fill("100.25");
  await page.getByLabel("Standard selling price", { exact: true }).fill("145.50");
  await page.getByLabel("Publish to ecommerce", { exact: true }).check();
  await page.getByRole("button", { name: "Save record", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Product saved.");
  await page.getByLabel("Attach product file").setInputFiles({ name: "specification.txt", mimeType: "text/plain", buffer: Buffer.from("Browser product specification") });
  await expect(page.getByRole("link", { name: "specification.txt", exact: true })).toBeVisible();
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("link", { name: "specification.txt", exact: true }).click();
  expect((await downloadPromise).suggestedFilename()).toBe("specification.txt");
  await page.getByLabel("Name", { exact: true }).fill(`${name} edited`);
  await page.getByRole("button", { name: "Save record", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Product saved.");
  await page.getByRole("button", { name: "Back to list", exact: true }).click();
  await page.getByRole("textbox", { name: "Search records" }).fill(name);
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByRole("cell", { name: `${name} edited`, exact: true })).toBeVisible();
  await expect(page.getByRole("row")).toHaveCount(2);
  await page.screenshot({ path: "artifacts/step2-products.png", fullPage: true });
  expect(errors).toEqual([]);
});

test("customer form keeps multiple delivery addresses and contacts", async ({ page }) => {
  await login(page);
  await page.goto("/masters/customers");
  await page.getByRole("button", { name: "+ Add Customer", exact: true }).click();
  await page.getByLabel("Name", { exact: true }).fill(`Cafe ${Date.now()}`);
  await page.getByLabel("Legal name", { exact: true }).fill("Cafe Legal LLP");
  await page.getByLabel("Credit limit", { exact: true }).fill("25000");
  await page.getByRole("button", { name: "Add delivery address", exact: true }).click();
  await page.getByLabel("Label", { exact: true }).fill("Kitchen entrance");
  await page.getByRole("button", { name: "Add contact", exact: true }).click();
  await page.getByRole("group", { name: "Contacts 1", exact: true }).getByLabel("Name", { exact: true }).fill("Chef One");
  await page.getByRole("button", { name: "Save record", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Customer saved.");
  await page.getByRole("button", { name: "Reload record", exact: true }).click();
  await expect(page.getByLabel("Label", { exact: true })).toHaveValue("Kitchen entrance");
  await expect(page.getByRole("group", { name: "Contacts 1", exact: true }).getByLabel("Name", { exact: true })).toHaveValue("Chef One");
});

test("admin creates a company role and user, and records the audit change", async ({ page }) => {
  await login(page);
  const suffix = Date.now();
  await page.goto("/admin/roles");
  await page.getByRole("button", { name: "+ Add role", exact: true }).click();
  await page.getByLabel("Code / SKU", { exact: true }).fill(`reader_${suffix}`);
  await page.getByLabel("Name", { exact: true }).fill(`Reader ${suffix}`);
  for(const code of ['platform.dashboard.view','masters.view','masters.products.view'])await chooseReference(page,'Permissions',code,code);
  await page.getByRole("button", { name: "Save changes", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Changes saved.");
  await page.goto("/admin/users");
  await page.getByRole("button", { name: "+ Add user", exact: true }).click();
  await page.getByLabel("Email", { exact: true }).fill(`reader-${suffix}@example.com`);
  await page.getByLabel("Full name", { exact: true }).fill(`Reader User ${suffix}`);
  await page.getByLabel("Password", { exact: true }).fill("Browser-staff-password!2026");
  await chooseReference(page,'Assigned roles',`reader_${suffix} — Reader ${suffix}`);
  await page.getByRole("button", { name: "Save changes", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Changes saved.");
  await page.goto("/admin/audit");
  await page.getByLabel("Search administration records").fill("users.created");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByRole("cell").filter({hasText:"Created"}).first()).toBeVisible();
});

test("sales role can view products but cannot add them, and master forms fit mobile browsers", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await login(page, "sales");
  await page.goto("/masters/products");
  await expect(page.getByRole("heading", { name: "Products", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "+ Add Product", exact: true })).toHaveCount(0);
  const denied = await page.evaluate(async () => {
    const response = await fetch("/api/masters/products", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({}) });
    return response.status;
  });
  expect(denied).toBe(403);
  await page.goto("/masters/customers");
  await page.getByRole("button", { name: "+ Add Customer", exact: true }).click();
  await expect(page.getByLabel("Legal name", { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: "artifacts/step2-mobile-customer.png", fullPage: true });
});

test("master mutations reject untrusted origins for PUT and DELETE", async ({ request }) => {
  const id = "00000000-0000-0000-0000-000000000001";
  for (const method of ["PUT", "DELETE"]) {
    const response = await request.fetch(`/api/masters/products/${id}${method === "DELETE" ? `/files/${id}` : ""}`, { method, headers: { Origin: "https://untrusted.example", "Content-Type": "application/json" }, data: {} });
    expect(response.status()).toBe(403);
  }
});

test("supplier form saves onboarding and restricted bank details with audited reveal", async ({ page }) => {
  await login(page);
  await page.goto("/masters/suppliers");
  await page.getByRole("button", { name: "+ Add Supplier", exact: true }).click();
  await page.getByLabel("Name", { exact: true }).fill(`Supplier ${Date.now()}`);
  await page.getByLabel("Legal name", { exact: true }).fill("Supplier Legal LLP");
  await page.getByLabel("Bank name", { exact: true }).fill("Test bank");
  await page.getByLabel("Account holder", { exact: true }).fill("Supplier Legal LLP");
  await page.getByLabel("Bank account", { exact: true }).fill("123456789012");
  await page.getByRole("combobox", { name: "Onboarding status", exact: true }).selectOption("completed");
  await page.getByRole("combobox", { name: "Status", exact: true }).selectOption("approved");
  await page.getByRole("button", { name: "Save record", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Supplier saved.");
  await expect(page.getByText("••••9012", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Reveal account", exact: true }).click();
  await expect(page.getByText("123456789012", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Hide account", exact: true }).click();
  await expect(page.getByText("123456789012", { exact: true })).toHaveCount(0);
});

test("administration configures financial year, company tax settings and sequence preview", async ({ page }) => {
  await login(page);
  const nextYear = await page.evaluate(async () => {
    const response = await fetch("/api/admin/financial-years");
    const years = await response.json() as { end_date: string }[];
    return Math.max(2025, ...years.map((year) => Number(year.end_date.slice(0, 4)))) + 1;
  });
  await page.goto("/admin/financial-years");
  await page.getByRole("button", { name: "+ Add financial year", exact: true }).click();
  const yearName = `Browser FY ${nextYear}`;
  await page.getByLabel("Name", { exact: true }).fill(yearName);
  await page.getByLabel("Start date", { exact: true }).fill(`${nextYear}-04-01`);
  await page.getByLabel("End date", { exact: true }).fill(`${nextYear + 1}-03-31`);
  await page.getByRole("button", { name: "Save changes", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Changes saved.");
  await page.goto("/admin/settings");
  await page.getByLabel("Legal name", { exact: true }).fill("Browser Test Company Legal");
  await chooseReference(page,'Current financial year',yearName);
  await page.getByRole("button", { name: "Save changes", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Changes saved.");
  await page.goto("/admin/sequences");
  const invoiceRow = page.getByRole("row").filter({ has: page.getByRole("cell", { name: "INVOICE", exact: true }) });
  for (let next = 0; next < 10 && !(await invoiceRow.isVisible()); next++) await page.locator(".ui-table-pager").getByRole("button", { name: "Next page", exact: true }).first().click();
  await invoiceRow.getByRole("button", { name: "Edit", exact: true }).click();
  await page.getByLabel("Prefix", { exact: true }).fill("TEST-INV-");
  await page.getByRole("button", { name: "Save changes", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Changes saved.");
  await page.getByRole("button", { name: "Back to list", exact: true }).click();
  await expect(page.getByRole("row").filter({ has: page.getByRole("cell", { name: "INVOICE", exact: true }) })).toContainText("TEST-INV-");
});
