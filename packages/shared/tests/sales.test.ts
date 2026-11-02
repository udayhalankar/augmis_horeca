import assert from "node:assert/strict";
import test from "node:test";
import { createCommandIssuer, enqueueSalesDraft, synchronizeSalesDrafts, type SalesDraftStore, type SalesLocalDraft } from "../src/index.ts";
function store(): SalesDraftStore { const scopes = new Map<string, SalesLocalDraft[]>(); return { async list(s) { return scopes.get(s) || []; }, async save(s,d) { scopes.set(s,[...(scopes.get(s)||[]).filter((r) => r.command_id !== d.command_id),d]); }, async remove(s,id) { scopes.set(s,(scopes.get(s)||[]).filter((r) => r.command_id !== id)); } }; }
const draft: SalesLocalDraft = { command_id: "order-1", company_id: "company", user_id: "sales", created_at: "2026-10-30T09:00:00Z", values: { customer_id: "customer", lines: [{ product_id: "product", quantity: "2" }] }, state: "pending", error: "" };
test("sales retries retain command ID across unknown acknowledgements and create only server drafts", async () => {
  const queue = store(); await enqueueSalesDraft(queue,draft); const received = new Map<string, unknown>();
  await assert.rejects(synchronizeSalesDrafts(queue,"company:sales",async (d) => { received.set(d.command_id, { id: "server-draft", status: "draft" }); throw new Error("response lost"); }));
  assert.equal((await queue.list("company:sales"))[0].command_id,draft.command_id);
  let result; await synchronizeSalesDrafts(queue,"company:sales",async (d) => received.get(d.command_id),(_,r) => { result = r; });
  assert.equal(received.size,1); assert.deepEqual(result,{ id: "server-draft", status: "draft" }); assert.equal((await queue.list("company:sales")).length,0);
});
test("sales validation failures require review and do not block other valid drafts", async () => {
  const queue = store(); await enqueueSalesDraft(queue,draft); await enqueueSalesDraft(queue,{...draft,command_id:"order-2"});
  await synchronizeSalesDrafts(queue,"company:sales",async (d) => { if(d.command_id === "order-1") throw Object.assign(new Error("Customer blocked"),{status:409}); return { status:"draft" }; });
  assert.equal((await queue.list("company:sales")).length,1); assert.equal((await queue.list("company:sales"))[0].state,"needs_review");
  await synchronizeSalesDrafts(queue,"company:sales",async () => { assert.fail("Review drafts must not resubmit automatically"); });
});
test("sales drafts are isolated per company/user and duplicate commands are rejected", async () => {
  const queue = store(); await enqueueSalesDraft(queue,draft); await assert.rejects(enqueueSalesDraft(queue,draft));
  assert.equal((await queue.list("company:other")).length,0); await queue.save("company:other",draft);
  await assert.rejects(synchronizeSalesDrafts(queue,"company:other",async () => { assert.fail("Wrong actor"); }));
});
test("sales auth expiry retains pending draft for the same actor", async () => {
  const queue = store(); await enqueueSalesDraft(queue,draft); await assert.rejects(synchronizeSalesDrafts(queue,"company:sales",async () => { throw {status:401}; }));
  assert.equal((await queue.list("company:sales"))[0].state,"pending");
});
test("command IDs survive reordered payload keys, change on edits, and reset only on acknowledgement", () => {
  let id = 0; const issuer = createCommandIssuer(() => String(++id));
  assert.equal(issuer.issue("confirm",{version:1,note:"ok"}),"1"); assert.equal(issuer.issue("confirm",{note:"ok",version:1}),"1");
  assert.equal(issuer.issue("confirm",{version:2,note:"ok"}),"2"); issuer.acknowledge(); assert.equal(issuer.issue("confirm",{version:2,note:"ok"}),"3");
});
