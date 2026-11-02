"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { flushQueue, makeNoteOperation, type QueuedOperation } from "@nexahoreca/shared";
import { ApiError, type SyncedNote } from "@nexahoreca/api-client";
import { api } from "@/lib/api";
import { queueStore } from "@/lib/queue";
import { useSession } from "./session-provider";

function subscribeOnline(callback: () => void) {
  window.addEventListener("online", callback); window.addEventListener("offline", callback);
  return () => { window.removeEventListener("online", callback); window.removeEventListener("offline", callback); };
}

export function SyncPanel() {
  const { user } = useSession();
  const scope = `${user!.company_id}:${user!.id}`;
  const [text, setText] = useState("");
  const [entries, setEntries] = useState<QueuedOperation[]>([]);
  const [notes, setNotes] = useState<SyncedNote[]>([]);
  const [message, setMessage] = useState("");
  const online = useSyncExternalStore(subscribeOnline, () => navigator.onLine, () => true);
  const [busy, setBusy] = useState(false);
  const running = useRef(false);
  const mounted = useRef(true);
  const refresh = useCallback(() => queueStore.list(scope).then(async (pending) => {
    if (mounted.current) setEntries(pending);
    if (navigator.onLine) {
      try { const rows = await api.notes(); if (mounted.current) setNotes(rows); }
      catch (error) { if (!(error instanceof ApiError && error.status === 0)) throw error; }
    }
  }), [scope]);
  const sync = useCallback(async () => {
    if (running.current || !navigator.onLine) return;
    running.current = true;
    try {
      await queueStore.list(scope);
      if (mounted.current) setBusy(true);
      await flushQueue(scope, queueStore, api.synchronize);
      await refresh();
    } catch (error) { if (mounted.current) setMessage(error instanceof Error ? error.message : "Could not synchronize."); }
    finally { running.current = false; if (mounted.current) setBusy(false); }
  }, [scope, refresh]);
  useEffect(() => {
    mounted.current = true;
    const update = () => { if (navigator.onLine) void sync(); };
    void refresh().then(() => sync()).catch((error: Error) => setMessage(error.message));
    window.addEventListener("online", update); window.addEventListener("offline", update);
    const interval = setInterval(() => { if (document.visibilityState === "visible") void sync(); }, 30000);
    return () => { mounted.current = false; clearInterval(interval); window.removeEventListener("online", update); window.removeEventListener("offline", update); };
  }, [sync, refresh]);
  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); setMessage("");
    try {
      const operation = makeNoteOperation(crypto.randomUUID(), text, { user_id: user!.id, company_id: user!.company_id });
      await queueStore.save(scope, { operation, state: "pending", error: "" });
      setText(""); await refresh(); void sync();
    } catch (error) { setMessage(error instanceof Error ? error.message : "Cannot save your note."); }
  }
  async function discard(id: string) {
    await queueStore.remove(scope, id); await refresh();
  }
  return <section className="panel sync-panel"><div className="panel-heading"><div><p className="eyebrow">BROWSER + MOBILE</p><h2>Field notes</h2></div><span className={`badge ${online ? "success" : "warning"}`}>{online ? "Online" : "Offline"}</span></div><p className="muted">A foundation workspace for testing notes across your devices. Notes saved offline will sync when this app is open and connected.</p><form onSubmit={save}><label htmlFor="field-note">New note</label><textarea id="field-note" maxLength={2000} value={text} onChange={(event) => setText(event.target.value)} placeholder="Add a work note…" required /><div className="form-actions"><span className="muted">{entries.length} awaiting sync</span><button type="button" className="button-secondary" disabled={busy || !online} onClick={() => void sync()}>{busy ? "Syncing…" : "Sync now"}</button><button className="button-primary" type="submit" disabled={!text.trim()}>Save note</button></div></form>{message && <p role="alert" className="error-box">{message}</p>}<div className="note-list">{entries.map((entry) => <article key={entry.operation.client_id}><p>{entry.operation.payload.text}</p><span className="badge warning">{entry.state === "needs_review" ? "Needs review" : "Pending sync"}</span>{entry.error && <small>{entry.error}</small>}<button className="button-text" onClick={() => void discard(entry.operation.client_id)}>Discard</button></article>)}{notes.slice(0, 5).map((note) => <article key={note.id}><p>{note.text}</p><small>{new Date(note.created_at).toLocaleString()}</small><span className="badge success">Synced</span></article>)}{!entries.length && !notes.length && <p className="empty-state">Your work notes will appear here.</p>}</div></section>;
}
