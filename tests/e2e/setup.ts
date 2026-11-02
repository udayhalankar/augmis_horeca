import { execFileSync } from "node:child_process";
import path from "node:path";

export default function setup() {
  process.env.MIGRATION_E2E_CODE=Date.now().toString();
  process.env.MIGRATION_E2E_CODE=Date.now().toString();
  const cwd = path.resolve("services/api");
  const python = path.join(cwd, ".venv/Scripts/python.exe");
  const env = { ...process.env, DATABASE_URL: process.env.TEST_DATABASE_URL };
  execFileSync(python, ["-m", "alembic", "upgrade", "head"], { cwd, env, stdio: "pipe" });
  execFileSync(python, ["-m", "app.e2e_seed"], { cwd, env, stdio: "pipe" });
}
