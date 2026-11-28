import {chooseReference} from './reference-fixtures';
import { expect, test, type Page } from "@playwright/test";

const origin = "http://127.0.0.1:3005";
type Master = { id: string; values: Record<string, unknown> };

async function login(page: Page, role = "owner") {
  await page.goto("/login");
  await page.getByLabel("Work email").fill(`browser-${role}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill("Browser-test-only!2026");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
}

async function post(page: Page, path: string, data: unknown) {
  const response = await page.request.post(`/api/${path}`, { headers: { Origin: origin }, data });
  expect(response.status(), await response.text()).toBe(200);
  return response.json();
}

async function setup(page: Page) {
  await login(page);
  const stamp = `${Date.now()}-${Math.floor(Math.random() * 10000)}`;
  const uoms = await (await page.request.get("/api/masters/lookups/uoms")).json() as { id: string; code: string }[];
  const ea = uoms.find((u) => u.code === "EA")!.id;
  const carton = uoms.find((u) => u.code === "CTN")!.id;
  const lists = await (await page.request.get("/api/masters/lookups/price-lists?q=STANDARD")).json() as { id: string; code: string }[];
  const standard = lists.find((p) => p.code === "STANDARD")!.id;
  const product: Master = await post(page, "masters/products", { code: `PRICE-${stamp}`, name: `Pricing product ${stamp}`,
    uom_id: ea, purchase_uom_id: carton, sales_uom_id: carton, conversion_factor: "12", sales_conversion_factor: "12",
    standard_cost: "60", standard_selling_price: "100", minimum_margin: "20", gst_rate: "18", publish_to_ecommerce: true });
  const customer: Master = await post(page, "masters/customers", { code: `C-${stamp}`, name: `Pricing cafe ${stamp}`,
    legal_name: `Pricing Cafe ${stamp} LLP`, price_list_id: standard });
  const policy = await (await page.request.get("/api/pricing/policy")).json();
  const configured = await page.request.put("/api/pricing/policy", { headers: { Origin: origin }, data: {
    ...policy, minimum_margin: "0", maximum_salesperson_discount: "10", approval_threshold: "25",
    minimum_order: "500", free_delivery_threshold: "1000", quote_validity_days: 7 } });
  expect(configured.status()).toBe(200);
  const preview = await post(page, "pricing/calculate", { customer_id: customer.id, product_id: product.id, quantity: "1" });
  return { product, customer, carton, ea, standard, day: preview.pricing_date as string };
}

async function choose(page:Page,label:string,search:string,value:string){await chooseReference(page,label,search,value);}

async function selectEnquiry(page: Page, data: Awaited<ReturnType<typeof setup>>, quantity = "1") {
  await choose(page, "Customer", String(data.customer.values.code), data.customer.id);
  const line = page.getByRole("group", { name: "Lines 1", exact: true });
  await chooseReference(line,'Product',String(data.product.values.code),data.product.id);
  await line.getByLabel("Quantity", { exact: true }).fill(quantity);
}

test("price list administration feeds the calculator with slab, promotion and approval trace", async ({ page }) => {
  test.setTimeout(60000);
  const data = await setup(page);
  await page.goto("/pricing/price-items");
  await page.getByRole("button", { name: "+ Add rule", exact: true }).click();
  await choose(page, "Price list", "STANDARD", data.standard);
  await choose(page, "Product", String(data.product.values.code), data.product.id);
  await choose(page, "Price UOM", "CTN", data.carton);
  await page.getByLabel("Unit price", { exact: true }).fill("1000");
  await page.getByRole("button", { name: "Save pricing rule", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Pricing configuration saved.");
  await post(page, "pricing/quantity-slabs", { product_id: data.product.id, uom_id: data.carton, min_quantity: "6", max_quantity: "20", discount_percent: "5" });
  await post(page, "pricing/promotions", { name: "Browser product promotion", product_id: data.product.id,
    discount_percent: "10", effective_from: data.day, effective_to: data.day });
  await page.goto("/pricing/calculator");
  await selectEnquiry(page, data, "6");
  await page.getByLabel("Salesperson discount", { exact: true }).fill("5");
  await page.getByRole("button", { name: "Calculate basket", exact: true }).click();
  const result = page.getByRole("region", { name: "Pricing result" });
  await expect(result.getByText(/5,750\.73/).first()).toBeVisible();
  await expect(result.getByText("Approval required", { exact: true })).toBeVisible();
  await result.getByText("How this price was calculated", { exact: true }).click();
  await expect(result.getByRole("cell", { name: "Browser product promotion" })).toBeVisible();
  await expect(result.getByText("Price is below the minimum margin", { exact: true }).first()).toBeVisible();
  await page.screenshot({ path: "artifacts/step3-pricing-breakdown.png", fullPage: true });
  await page.getByLabel("Quantity", { exact: true }).fill("7");
  await expect(page.getByRole("region", { name: "Pricing result" })).toHaveCount(0);
});

test("CRM, commerce and sales screens call the same pricing service", async ({ page }) => {
  test.setTimeout(60000);
  const data = await setup(page);
  await post(page, "pricing/customer-prices", { customer_id: data.customer.id, product_id: data.product.id, uom_id: data.carton, unit_price: "900" });
  const results: Record<string, unknown>[] = [];
  for (const scope of ["crm", "commerce", "sales"]) {
    await page.goto(`/modules/${scope}`);
    if (["crm", "sales", "commerce"].includes(scope)) await page.getByRole("navigation", { name: scope === "crm" ? "CRM navigation" : scope === "sales" ? "Sales navigation" : "Commerce navigation" }).getByRole("tab", { name: "Price enquiry", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Price calculator", exact: true })).toBeVisible();
    await selectEnquiry(page, data, "2");
    const response = page.waitForResponse((r) => r.url().endsWith(`/api/${scope}/pricing/basket`) && r.request().method() === "POST");
    await page.getByRole("button", { name: "Calculate basket", exact: true }).click();
    const calculated = await response;
    expect(calculated.status()).toBe(200);
    results.push(await calculated.json());
    await expect(page.getByRole("region", { name: "Pricing result" }).getByText(/2,124\.00/).first()).toBeVisible();
  }
  for (const field of ["net_amount", "tax_amount", "discount_amount", "approval_required", "total_before_delivery"]) {
    expect(results[0][field]).toEqual(results[1][field]); expect(results[1][field]).toEqual(results[2][field]);
  }
});

test("commercial rule forms show minimum-order and discount-limit decisions", async ({ page }) => {
  test.setTimeout(45000);
  const data = await setup(page);
  await page.goto("/pricing/policy");
  await page.getByLabel("Maximum salesperson discount", { exact: true }).fill("2");
  await page.getByLabel("Approval threshold", { exact: true }).fill("3");
  await page.getByLabel("Minimum order", { exact: true }).fill("2500");
  await page.getByLabel("Free delivery threshold", { exact: true }).fill("5000");
  await page.getByRole("button", { name: "Save pricing rule", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Pricing configuration saved.");
  await page.goto("/pricing/calculator");
  await selectEnquiry(page, data);
  await page.getByLabel("Salesperson discount", { exact: true }).fill("5");
  await page.getByRole("button", { name: "Calculate basket", exact: true }).click();
  const result = page.getByRole("region", { name: "Pricing result" });
  await expect(result.getByText("Order subtotal is below the minimum order", { exact: true })).toBeVisible();
  await expect(result.getByText("Requested salesperson discount exceeds the allowed limit", { exact: true }).first()).toBeVisible();
  await expect(result.getByText("Total discount exceeds the approval threshold", { exact: true }).first()).toBeVisible();
});

test("pricing edits preserve conflict feedback and reload the latest version", async ({ page }) => {
  test.setTimeout(45000);
  const data = await setup(page);
  const rule = await post(page, "pricing/price-items", { price_list_id: data.standard, product_id: data.product.id, uom_id: data.carton, unit_price: "1000" });
  await page.goto("/pricing/price-items");
  await page.getByLabel("Search pricing rules").fill(String(data.product.values.code));
  await page.getByRole("button", { name: "Search", exact: true }).click();
  const row = page.getByRole("row").filter({ hasText: String(data.product.values.code) });
  await expect(row).toHaveCount(1);
  await row.getByRole("button", { name: "Edit", exact: true }).click();
  await expect(page.getByLabel("Unit price", { exact: true })).toHaveValue("1000.0000");
  const updated = await page.request.put(`/api/pricing/price-items/${rule.id}`, { headers: { Origin: origin }, data: { ...rule.values, unit_price: "999" } });
  expect(updated.status()).toBe(200);
  await page.getByLabel("Unit price", { exact: true }).fill("800");
  await page.getByRole("button", { name: "Save pricing rule", exact: true }).click();
  await expect(page.getByRole("alert").filter({ hasText: "changed since you opened" })).toBeVisible();
  await expect(page.getByLabel("Unit price", { exact: true })).toHaveValue("800");
  await page.getByRole("button", { name: "Reload rule", exact: true }).click();
  await expect(page.getByLabel("Unit price", { exact: true })).toHaveValue("999.0000");
});

test("sales pricing is read only and does not offer date or price-list overrides", async ({ page }) => {
  const data = await setup(page);
  await page.getByRole('button',{name:/^Account menu/}).click();await page.getByRole('menuitem',{name:'Sign out',exact:true}).click();
  await expect(page).toHaveURL(/\/login$/);
  await login(page, "sales");
  await page.goto("/pricing/promotions");
  await expect(page.getByRole("heading", { name: "Promotions", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "+ Add rule", exact: true })).toHaveCount(0);
  const denied = await page.request.post("/api/pricing/promotions", { headers: { Origin: origin }, data: {} });
  expect(denied.status()).toBe(403);
  await page.goto("/pricing/calculator");
  await expect(page.getByLabel("Pricing date", { exact: true })).toHaveCount(0);
  await expect(page.getByRole("combobox", { name: "Price list override", exact: true })).toHaveCount(0);
  await selectEnquiry(page, data);
  await page.getByRole("button", { name: "Calculate basket", exact: true }).click();
  await expect(page.getByRole("region", { name: "Pricing result" })).toBeVisible();
});

test("pricing calculator fits a mobile browser and blocks cross-origin commands", async ({ page }) => {
  await setup(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/pricing/calculator");
  await expect(page.getByRole("button", { name: "Calculate basket", exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: "artifacts/step3-mobile-pricing.png", fullPage: true });
  const denied = await page.request.post("/api/pricing/basket", { headers: { Origin: "https://untrusted.example" }, data: {} });
  expect(denied.status()).toBe(403);
});




