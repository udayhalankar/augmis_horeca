import * as SQLite from "expo-sqlite";
import type { CRMNoteDraft, CRMNoteStore } from "@nexahoreca/shared";
let database: Promise<SQLite.SQLiteDatabase> | null = null;
async function open() {
  database ??= (async () => { const db = await SQLite.openDatabaseAsync("nexahoreca-crm.db"); await db.execAsync("PRAGMA journal_mode = WAL; CREATE TABLE IF NOT EXISTS visit_notes (scope TEXT NOT NULL, id TEXT NOT NULL, visit_id TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(scope,id), UNIQUE(scope,visit_id));"); return db; })();
  return database;
}
export const crmNoteStore: CRMNoteStore = {
  async list(scope) { return (await (await open()).getAllAsync<{ payload: string }>("SELECT payload FROM visit_notes WHERE scope = ? ORDER BY rowid", scope)).map((r) => JSON.parse(r.payload) as CRMNoteDraft); },
  async put(scope, draft) { await (await open()).runAsync("INSERT INTO visit_notes (scope,id,visit_id,payload) VALUES (?,?,?,?)", scope, draft.command_id, draft.visit_id, JSON.stringify(draft)); },
  async remove(scope, id) { await (await open()).runAsync("DELETE FROM visit_notes WHERE scope = ? AND id = ?", scope, id); },
};
