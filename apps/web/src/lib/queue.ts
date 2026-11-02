import type { QueuedOperation, QueueStore } from "@nexahoreca/shared";

type Stored = QueuedOperation & { key: string; scope: string };
let database: Promise<IDBDatabase> | null = null;
function open() {
  database ??= new Promise<IDBDatabase>((resolve, reject) => {
    const request = indexedDB.open("nexahoreca-offline", 1);
    request.onupgradeneeded = () => { request.result.createObjectStore("operations", { keyPath: "key" }); };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => { database = null; reject(new Error("Offline storage is unavailable on this browser.")); };
  });
  return database;
}

async function mutate(action: (store: IDBObjectStore) => void) {
  const db = await open();
  await new Promise<void>((resolve, reject) => {
    const transaction = db.transaction("operations", "readwrite");
    action(transaction.objectStore("operations"));
    transaction.oncomplete = () => resolve();
    transaction.onerror = () => reject(new Error("Could not save offline changes."));
    transaction.onabort = () => reject(new Error("Offline storage was interrupted."));
  });
}

export const queueStore: QueueStore = {
  async list(scope) {
    const db = await open();
    return new Promise((resolve, reject) => {
      const request = db.transaction("operations").objectStore("operations").getAll();
      request.onsuccess = () => resolve((request.result as Stored[]).filter((entry) => entry.scope === scope)
        .sort((a, b) => a.operation.client_created_at.localeCompare(b.operation.client_created_at)));
      request.onerror = () => reject(new Error("Could not read offline changes."));
    });
  },
  save: (scope, entry) => mutate((store) => { store.put({ ...entry, scope, key: `${scope}:${entry.operation.client_id}` }); }),
  remove: (scope, id) => mutate((store) => { store.delete(`${scope}:${id}`); }),
  async clear(scope) { for (const entry of await this.list(scope)) await this.remove(scope, entry.operation.client_id); },
};
