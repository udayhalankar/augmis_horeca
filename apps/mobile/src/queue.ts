import * as SQLite from "expo-sqlite";
import type { QueueStore, QueuedOperation } from "@nexahoreca/shared";

let database: Promise<SQLite.SQLiteDatabase> | null = null;
async function open() {
  database ??= (async () => {
    const db = await SQLite.openDatabaseAsync("nexahoreca-offline.db");
    await db.execAsync("PRAGMA journal_mode = WAL; CREATE TABLE IF NOT EXISTS pending_operations (scope TEXT NOT NULL, id TEXT NOT NULL, entry TEXT NOT NULL, PRIMARY KEY (scope, id));");
    return db;
  })();
  return database;
}

export const queueStore: QueueStore = {
  async list(scope) {
    const rows = await (await open()).getAllAsync<{ entry: string }>("SELECT entry FROM pending_operations WHERE scope = ? ORDER BY rowid", scope);
    return rows.map((row) => JSON.parse(row.entry) as QueuedOperation);
  },
  async save(scope, entry) {
    await (await open()).runAsync("INSERT INTO pending_operations (scope, id, entry) VALUES (?, ?, ?) ON CONFLICT(scope, id) DO UPDATE SET entry=excluded.entry", scope, entry.operation.client_id, JSON.stringify(entry));
  },
  async remove(scope, id) { await (await open()).runAsync("DELETE FROM pending_operations WHERE scope = ? AND id = ?", scope, id); },
  async clear(scope) { await (await open()).runAsync("DELETE FROM pending_operations WHERE scope = ?", scope); },
};
