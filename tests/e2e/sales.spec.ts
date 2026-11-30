import {chooseReference} from './reference-fixtures';
import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";
import {warehouse,fulfil} from './wms-fixtures';
const origin = "http://127.0.0.1:3005";
async function login(page: Page, role = "owner") { await page.goto("/login"); await page.getByLabel("Work email").fill(`browser-${role}@example.com`); await page.getByLabel("Password", { exact:true }).fill("Browser-test-only!2026"); await page.getByRole("button", {name:"Sign in",exact:true}).click(); await expect(page).toHaveURL(/\/dashboard$/); }
async function post(page: Page, path: string, data: unknown) { const r = await page.request.post(`/api/${path}`,{headers:{Origin:origin},data}); expect(r.status(),await r.text()).toBe(200); return r.json(); }
async function tab(page: Page, name: string) { await page.getByRole("navigation",{name:"Sales navigation"}).getByRole("tab",{name,exact:true}).click(); }
async function choose(page:Page,label:string,value:string,search:string){await chooseReference(page,label,search,value);}
async function setup(page: Page) {
  await login(page); const stamp = `${Date.now()}-${Math.floor(Math.random()*10000)}`;
  const uoms = await (await page.request.get("/api/masters/lookups/uoms?q=EA")).json(); const ea = uoms.find((u:{code:string})=>u.code === "EA").id;
  const terms = await (await page.request.get("/api/masters/lookups/payment-terms?q=NET7")).json(); const term = terms.find((u:{code:string})=>u.code === "NET7").id;
  const users = await (await page.request.get("/api/admin/users?q=browser-sales%40example.com")).json(); const sales = users.items.find((u:{email:string})=>u.email === "browser-sales@example.com");
  const standard = (await (await page.request.get("/api/masters/lookups/price-lists?q=STANDARD")).json()).find((u:{code:string})=>u.code === "STANDARD").id;
  const product = await post(page,"masters/products",{code:`SO-P-${stamp}`,name:`Sales product ${stamp}`,uom_id:ea,purchase_uom_id:ea,sales_uom_id:ea,standard_cost:"60",standard_selling_price:"100",minimum_margin:"0",gst_rate:"18"});
  const customer = await post(page,"masters/customers",{code:`SO-C-${stamp}`,name:`Sales cafe ${stamp}`,legal_name:`Sales Cafe ${stamp} LLP`,sales_executive_id:sales.id,payment_term_id:term,price_list_id:standard,credit_limit:"1000",billing_address:{line1:"12 Market Road",city:"Bengaluru",country:"India"}});
  const policy = await (await page.request.get("/api/pricing/policy")).json(); const r = await page.request.put("/api/pricing/policy",{headers:{Origin:origin},data:{...policy,minimum_margin:"0",maximum_salesperson_discount:"0",approval_threshold:"100",minimum_order:"0",free_delivery_threshold:null,quote_validity_days:7}}); expect(r.status()).toBe(200);
  const today = (await (await page.request.get("/api/sales/overview")).json()).today;
  const values = {customer_id:customer.id,delivery_method:"delivery",lines:[{product_id:product.id,quantity:"1"}]};
  return {product,customer,sales,today,values};
}
async function action(page:Page,name:string,note="") { await page.getByRole("button",{name,exact:true}).click(); if(note) await page.getByLabel("Decision note",{exact:true}).fill(note); await page.getByRole("button",{name:"Apply action",exact:true}).click(); }

test("quotation capture preserves revisions and converts an approved quote into confirmed demand",async({page})=>{
  test.setTimeout(90000); const data = await setup(page); await page.goto("/sales"); await tab(page,"Quotations"); await page.getByRole("button",{name:"+ New quotation",exact:true}).click();
  await choose(page,"Customer",data.customer.id,data.customer.values.code); await choose(page,"Product",data.product.id,data.product.values.code);
  await page.getByRole("button",{name:"Save quotation",exact:true}).click(); await expect(page.getByRole("button",{name:"Submit quotation",exact:true})).toBeVisible();
  await page.getByRole("button",{name:"Create new revision",exact:true}).click(); await page.getByLabel("Quantity",{exact:true}).fill("2"); await page.getByLabel("Revision note",{exact:true}).fill("Customer requested two units");
  await expect(page.getByRole("combobox",{name:"Customer",exact:true})).toBeDisabled(); await page.getByRole("button",{name:"Save quotation",exact:true}).click();
  await expect(page.getByRole("heading",{name:/Revision 2/})).toBeVisible(); await page.getByLabel("Quotation revision",{exact:true}).selectOption("1"); await expect(page.getByText("Historical revision · read only",{exact:true})).toBeVisible();
  await expect(page.getByRole("button",{name:"Submit quotation",exact:true})).toHaveCount(0); await page.getByRole("button",{name:"Reload current document",exact:true}).click();
  await action(page,"Submit quotation"); await expect(page.getByRole("button",{name:"Convert to confirmed Sales Order",exact:true})).toBeVisible();
  await action(page,"Convert to confirmed Sales Order"); await expect(page.getByText("Confirmed Sales Order: the central demand document. Quantities and accepted prices are locked.",{exact:true})).toBeVisible();
  await expect(page.getByRole("heading",{name:"Current credit check",exact:true})).toBeVisible(); await expect(page.getByText("Credit hold",{exact:true})).toBeVisible(); await page.screenshot({path:"artifacts/step5-confirmed-demand.png",fullPage:true});
});

test("a separate manager reviews field-sales margin and discount exceptions",async({page,browser})=>{
  test.setTimeout(90000); const data = await setup(page); const context = await browser.newContext(); const field = await context.newPage(); await login(field,"sales");
  const quote = await post(field,"sales/quotations",{...data.values,command_id:randomUUID(),lines:[{product_id:data.product.id,quantity:"1",salesperson_discount:"45"}]});
  await post(field,`sales/quotations/${quote.id}/submit`,{command_id:randomUUID(),version:quote.version});
  await page.goto("/approvals"); await page.getByLabel("Search records",{exact:true}).fill(quote.code); await page.getByRole("row").filter({hasText:quote.code}).getByRole("button",{name:"Review details",exact:true}).click();
  const detail = page.getByRole("dialog"); await detail.getByRole("button",{name:"Approve",exact:true}).click(); await detail.getByLabel("Reason / clarification",{exact:true}).fill("Manager approved this customer acquisition offer"); await detail.getByRole("button",{name:"Submit",exact:true}).click();
  await expect(detail).toContainText("approved"); const approved = await (await page.request.get(`/api/sales/quotations/${quote.id}`)).json(); expect(approved.status).toBe("approved"); await context.close();
});

test("finance position releases credit and external evidence advances each order stage",async({page})=>{
  test.setTimeout(90000); const data = await setup(page); let order = await post(page,"sales/orders",{...data.values,command_id:randomUUID()}); order = await post(page,`sales/orders/${order.id}/confirm`,{command_id:randomUUID(),version:order.version});
  let releaseCompanyDate!:()=>void;const companyDateReady=new Promise<void>(resolve=>{releaseCompanyDate=resolve;});
  await page.route("**/api/sales/overview",async route=>{await companyDateReady;await route.continue();});
  await page.goto("/sales"); await tab(page,"Credit positions");
  const verifyPosition=page.getByRole("button",{name:"Verify credit position",exact:true});
  try{await expect(verifyPosition).toBeDisabled();}finally{releaseCompanyDate();}
  await verifyPosition.click();await expect(page.getByLabel("As of date",{exact:true})).toHaveValue(data.today);await choose(page,"Customer",data.customer.id,data.customer.values.code);
  await page.getByLabel("Outstanding",{exact:true}).fill("0"); await page.getByLabel("Overdue",{exact:true}).fill("0"); await page.getByLabel("Source reference",{exact:true}).fill("Verified browser test statement"); await page.getByRole("button",{name:"Save verified position",exact:true}).click();
  await expect(page.getByRole("status")).toHaveText("Configuration saved and audited."); await tab(page,"Sales orders"); await page.getByRole("row").filter({hasText:order.code}).getByRole("button",{name:"Open",exact:true}).click(); await action(page,"Check / release credit");
  await expect(page.getByRole('link',{name:'Open warehouse',exact:true})).toBeVisible();const released=await(await page.request.get(`/api/sales/orders/${order.id}`)).json();await fulfil(page,released,await warehouse(page,data.product.id,5));await page.getByRole('button',{name:'Reload current document',exact:true}).click();
  for(const stage of ["Delivered"]) { await page.getByRole("button",{name:`Record ${stage}`,exact:true}).click(); await page.getByLabel("Evidence reference",{exact:true}).fill(`External-${stage}-001`); await page.getByRole("checkbox",{name:"I verified that the physical action is complete for every ordered quantity.",exact:true}).check(); await page.getByRole("button",{name:"Apply action",exact:true}).click(); await expect(page.getByText(`Evidence: External-${stage}-001`,{exact:true})).toBeVisible(); }
  await action(page,"Close reconciled order","Cannot hide unbilled exposure"); await expect(page.getByRole("alert").first()).toContainText("Finance must account");
  const positions = await (await page.request.get("/api/sales/credit-positions")).json(); const position = positions.find((p:{customer_id:string})=>p.customer_id === data.customer.id);
  await post(page,"sales/credit-positions",{command_id:randomUUID(),customer_id:data.customer.id,version:position.version,as_of_date:data.today,outstanding:"118",overdue:"0",source_reference:"Verified invoice reference",covered_orders:[{order_id:order.id,accounted_amount:"118"}]});
  await page.getByRole("button",{name:"Close action",exact:true}).click(); await page.getByRole("button",{name:"Reload current document",exact:true}).click(); await action(page,"Close reconciled order","Fully delivered and reconciled to verified receivables"); await expect(page.locator(".sales-document .badge").first()).toHaveText("Closed");
});

test("offline draft synchronization reprices once without confirming or duplicating an order",async({page,context})=>{
  test.setTimeout(90000); const data = await setup(page); await page.goto("/sales"); await tab(page,"Sales orders"); await page.getByRole("button",{name:"+ New sales order",exact:true}).click(); await choose(page,"Customer",data.customer.id,data.customer.values.code); await choose(page,"Product",data.product.id,data.product.values.code);
  await page.getByLabel("Customer reference",{exact:true}).fill(`OFFLINE-${data.customer.values.code}`); await context.setOffline(true); await page.getByRole("button",{name:"Save order draft on device",exact:true}).click(); await tab(page,"Device drafts (1)"); await expect(page.getByRole("heading",{name:"Order drafts on this device (1)",exact:true})).toBeVisible(); await context.setOffline(false);
  const p = data.product; const updated = await page.request.put(`/api/masters/products/${p.id}`,{headers:{Origin:origin},data:{...p.values,standard_selling_price:"120"}}); expect(updated.status()).toBe(200);
  await page.getByRole("button",{name:"Synchronize order drafts",exact:true}).click(); await expect(page.getByRole("heading",{name:"Order drafts on this device (0)",exact:true})).toBeVisible();
  const orders = await (await page.request.get(`/api/sales/orders?q=${data.customer.values.code}`)).json(); const all = await (await page.request.get(`/api/sales/orders?q=${encodeURIComponent(data.customer.values.name)}`)).json(); expect(all.total).toBe(1); expect(orders.total).toBe(0);
  const order = await (await page.request.get(`/api/sales/orders/${all.items[0].id}`)).json(); expect(order.status).toBe("draft"); expect(Number(order.snapshot.total_amount)).toBe(141.6);
});

test("repeat draft and cycle configuration reuse canonical products and current pricing",async({page})=>{
  test.setTimeout(90000); const data = await setup(page); await post(page,"sales/credit-positions",{command_id:randomUUID(),customer_id:data.customer.id,as_of_date:data.today,outstanding:"0",overdue:"0",source_reference:"Opening statement"});
  let order = await post(page,"sales/orders",{...data.values,command_id:randomUUID()}); order = await post(page,`sales/orders/${order.id}/confirm`,{command_id:randomUUID(),version:order.version}); await post(page,`sales/orders/${order.id}/release-credit`,{command_id:randomUUID(),version:order.version});
  await page.goto("/sales"); await tab(page,"Repeat orders"); const row = page.getByRole("row").filter({hasText:data.customer.values.name}); await row.getByRole("button",{name:"Edit profile",exact:true}).click(); await page.getByLabel("Cycle days",{exact:true}).fill("14"); await page.getByRole("button",{name:"Save repeat profile",exact:true}).click(); await expect(page.getByRole("status")).toHaveText("Configuration saved and audited."); await expect(page.getByRole("row").filter({hasText:data.customer.values.name})).toContainText("14 days");
  await tab(page,"Sales orders"); await page.getByRole("row").filter({hasText:order.code}).getByRole("button",{name:"Open",exact:true}).click(); await action(page,"Create repeat draft"); await expect(page.locator(".sales-document .badge").first()).toHaveText("Draft"); await expect(page.getByText(/Source: Repeat/)).toBeVisible(); await expect(page.getByRole("button",{name:"Confirm Sales Order",exact:true})).toBeVisible();
});

test("sales desk is usable on a narrow viewport and field roles cannot update finance positions",async({page})=>{
  test.setTimeout(60000); await login(page,"sales"); await page.setViewportSize({width:390,height:844}); await page.goto("/modules/sales"); await expect(page).toHaveURL(/\/sales$/); await expect(page.getByRole("heading",{name:"Sales desk",exact:true})).toBeVisible(); await tab(page,"Credit positions"); await expect(page.getByRole("button",{name:"Verify credit position",exact:true})).toHaveCount(0); expect((await page.request.post("/api/sales/credit-positions",{headers:{Origin:origin},data:{}})).status()).toBe(403); expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true); await page.screenshot({path:"artifacts/step5-mobile-web-sales.png",fullPage:true});
});



