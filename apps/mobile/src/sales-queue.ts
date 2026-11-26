import * as SQLite from "expo-sqlite";
import type { SalesDraftStore, SalesLocalDraft } from "@nexahoreca/shared";
let database: Promise<SQLite.SQLiteDatabase> | null = null;
async function open() {
  database ??= (async () => { const db = await SQLite.openDatabaseAsync("nexahoreca-sales.db"); await db.execAsync("PRAGMA journal_mode = WAL; CREATE TABLE IF NOT EXISTS order_drafts (scope TEXT NOT NULL, id TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(scope,id));"); return db; })();
  return database;
}
export const salesDraftStore: SalesDraftStore = {
  async list(scope) { return (await (await open()).getAllAsync<{ payload: string }>("SELECT payload FROM order_drafts WHERE scope = ? ORDER BY rowid", scope)).map((r) => JSON.parse(r.payload) as SalesLocalDraft); },
  async save(scope, draft) { await (await open()).runAsync("INSERT INTO order_drafts (scope,id,payload) VALUES (?,?,?) ON CONFLICT(scope,id) DO UPDATE SET payload=excluded.payload", scope, draft.command_id, JSON.stringify(draft)); },
  async remove(scope, id) { await (await open()).runAsync("DELETE FROM order_drafts WHERE scope = ? AND id = ?", scope, id); },
};
