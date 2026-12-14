import { defineConfig, devices } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";

const settings = Object.fromEntries(readFileSync(".env", "utf8").replace(/^\uFEFF/, "").split(/\r?\n/).filter((line) => line.includes("=") && !line.startsWith("#"))
  .map((line) => { const index = line.indexOf("="); return [line.slice(0, index), line.slice(index + 1).replace(/^['"]|['"]$/g, "")]; }));
const testUrl = settings.TEST_DATABASE_URL;
const reuseTestServers = process.env.NEXAHORECA_E2E_REUSE === '1';
if (!testUrl || !testUrl.endsWith("_test") || testUrl === settings.DATABASE_URL) throw new Error("Configure a separate TEST_DATABASE_URL before browser tests.");
process.env.TEST_DATABASE_URL = testUrl;
process.env.AUCTION_SCHEDULER_ENABLED = 'false';

export default defineConfig({
  testDir: "./tests/e2e",
  fullyParallel: false,
  workers: 1,
  expect: { timeout: 15000 },
  globalSetup: "./tests/e2e/setup.ts",
  use: { ...devices["Desktop Chrome"], channel: "msedge", baseURL: "http://127.0.0.1:3005", screenshot: "only-on-failure", trace: "retain-on-failure" },
  webServer: [
    { command: '".venv\\Scripts\\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8011', cwd: path.resolve("services/api"), url: "http://127.0.0.1:8011/api/v1/health", env: { DATABASE_URL: testUrl, REPEAT_SCHEDULER_ENABLED: "false", SERVICE_SCHEDULER_ENABLED: "false", APPROVAL_SCHEDULER_ENABLED: "false", WORK_SCHEDULER_ENABLED: "false", MAIL_ENABLED: "false", BACKUP_SCHEDULER_ENABLED: "false", BUSINESS_EVENTS_SCHEDULER_ENABLED: "false", COMPETITOR_WATCH_SCHEDULER_ENABLED: "false", SUPPLIER_FINDER_SCHEDULER_ENABLED: "false", OPENAI_API_KEY: "", ANTHROPIC_API_KEY: "", GEMINI_API_KEY: "", CASHFREE_CLIENT_ID: "", CASHFREE_CLIENT_SECRET: "", RECLAIM_NOTIFY_SCHEDULER_ENABLED: "false", RECLAIM_GEOCODER_URL: "", WHATSAPP_ACCESS_TOKEN: "", SECURITY_RATE_LIMIT: "10000", RECLAIM_CODES_PER_HOUR: "1000", RECLAIM_CODE_GAP_SECONDS: "0", UPLOAD_DIR: path.resolve("artifacts/e2e-uploads") }, stdout: "pipe", stderr: "pipe", reuseExistingServer: reuseTestServers, timeout: 60000 },
    { command: "npm run dev --workspace @nexahoreca/web -- --port 3005", url: "http://127.0.0.1:3005/login", env: { API_URL: "http://127.0.0.1:8011", NEXAHORECA_E2E: "1" }, reuseExistingServer: reuseTestServers, timeout: 120000 },
  ],
});

