import assert from "node:assert/strict";
import test from "node:test";
import { flushQueue, makeNoteOperation, visibleModules, type QueueStore, type QueuedOperation } from "../src/index";

function memoryStore(): QueueStore {
  const data = new Map<string, QueuedOperation>();
  return {
    list: async (scope) => [...data.entries()].filter(([key]) => key.startsWith(`${scope}:`)).map(([, value]) => value),
    save: async (scope, entry) => { data.set(`${scope}:${entry.operation.client_id}`, entry); },
    remove: async (scope, id) => { data.delete(`${scope}:${id}`); },
    clear: async (scope) => { for (const key of data.keys()) if (key.startsWith(`${scope}:`)) data.delete(key); },
  };
}
const actor = { user_id: "user", company_id: "company" };
const pending = (id: string): QueuedOperation => ({ operation: makeNoteOperation(id, "A note", actor), state: "pending", error: "" });

test("navigation exposes only granted modules", () => {
  assert.deepEqual(visibleModules(["crm.view", "sales.view"]).map((module) => module.id), ["crm", "sales"]);
  assert.deepEqual(visibleModules([]), []);
});
test("notes reject blank or oversized content", () => {
  assert.throws(() => makeNoteOperation("id", "  ", actor));
  assert.throws(() => makeNoteOperation("id", "x".repeat(2001), actor));
});
test("network failure preserves operation ID and retries exactly once after recovery", async () => {
  const store = memoryStore(); await store.save("user", pending("fixed-id"));
  await flushQueue("user", store, async () => { throw { status: 0 }; });
  assert.equal((await store.list("user"))[0].operation.client_id, "fixed-id");
  const sent: string[] = [];
  await flushQueue("user", store, async (operation) => { sent.push(operation.client_id); });
  await flushQueue("user", store, async (operation) => { sent.push(operation.client_id); });
  assert.deepEqual(sent, ["fixed-id"]);
});
test("conflicting content needs review and is not blindly retried", async () => {
  const store = memoryStore(); await store.save("user", pending("one"));
  await flushQueue("user", store, async () => { throw { status: 409 }; });
  assert.equal((await store.list("user"))[0].state, "needs_review");
  await flushQueue("user", store, async () => assert.fail("must not retry"));
});
test("authentication failure stops the queue without discarding pending work", async () => {
  const store = memoryStore(); await store.save("user", pending("one")); await store.save("user", pending("two"));
  let calls = 0;
  await flushQueue("user", store, async () => { calls++; throw { status: 401 }; });
  assert.equal(calls, 1); assert.equal((await store.list("user")).length, 2);
});
test("queue processing and cleanup never touch another user's pending work", async () => {
  const store = memoryStore(); await store.save("alice", pending("same")); await store.save("bob", pending("same"));
  await flushQueue("alice", store, async () => {});
  await store.clear("alice");
  assert.equal((await store.list("bob")).length, 1);
});
