import assert from "node:assert/strict";
import test from "node:test";
import { ApiError, createApiClient } from "../src/index";

test("parallel expired access requests share one refresh and retry with the new token", async () => {
  let token = "old", refreshes = 0;
  const client = createApiClient({ baseUrl: "https://api.example", getAccessToken: () => token,
    refreshSession: async () => { refreshes++; await new Promise((resolve) => setTimeout(resolve, 10)); token = "new"; return true; },
    fetcher: async (_input, init) => new Response(JSON.stringify({ id: "user" }), {
      status: (init?.headers as Record<string, string>).Authorization === "Bearer old" ? 401 : 200,
    }),
  });
  await Promise.all([client.me(), client.me()]);
  assert.equal(refreshes, 1);
});
test("permission errors retain server message and request reference", async () => {
  const client = createApiClient({ baseUrl: "", fetcher: async () => new Response(JSON.stringify({ error: { code: "permission_denied", message: "Access denied", request_id: "trace" } }), { status: 403 }) });
  await assert.rejects(client.me(), (error) => error instanceof ApiError && error.status === 403 && error.requestId === "trace");
});
test("failed refresh cannot cause an infinite retry loop", async () => {
  let attempts = 0;
  const client = createApiClient({ baseUrl: "", refreshSession: async () => true,
    fetcher: async () => { attempts++; return new Response('{}', { status: 401 }); } });
  await assert.rejects(client.me(), ApiError);
  assert.equal(attempts, 2);
});

test("authenticated receipt downloads preserve binary content across refresh", async () => {
  let token = "old";
  const client = createApiClient({ baseUrl: "https://api.example", getAccessToken: () => token,
    refreshSession: async () => { token = "new"; return true; },
    fetcher: async (_url, init) => (init?.headers as Record<string, string>).Authorization === "Bearer old"
      ? new Response('{}', { status: 401 }) : new Response('%PDF-1.4 receipt', { headers: { "content-type": "application/pdf" } }),
  });
  const blob = await client.crmDownloadReceipt("expense", "receipt");
  assert.equal(blob.type, "application/pdf"); assert.equal(await blob.text(), "%PDF-1.4 receipt");
});
