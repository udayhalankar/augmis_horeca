"use client";
/* Change history of one record, from the company audit trail: who changed what, and when. Shown to users who may read the audit history. */
import {useEffect, useState} from "react";
import type {AdminRecord} from "@nexahoreca/api-client";
import {auditAction, hasPermission} from "@nexahoreca/shared";
import {api} from "@/lib/api";
import {formatDateTime} from "@/lib/format";
import {useSession} from "@/components/session-provider";
import {AuditActor, AuditDetails} from "./audit-details";
import "./record-history.css";

export function RecordHistory({entityType, entityId, refresh = 0}: {entityType: string; entityId: string; refresh?: number}) {
  const {user} = useSession();
  const allowed = !!user && hasPermission(user.permissions, "platform.audit.view");
  const [rows, setRows] = useState<AdminRecord[] | null>(null); const [total, setTotal] = useState(0); const [page, setPage] = useState(1); const [error, setError] = useState("");
  useEffect(() => {
    if (!allowed) return;
    let live = true;
    api.request<{items: AdminRecord[]; total: number}>(`/admin/audit?${new URLSearchParams({entity_type: entityType, entity_id: entityId, page: String(page)})}`)
      .then(r => { if (live) { setRows(r.items); setTotal(r.total); setError(""); } }).catch((e: Error) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [allowed, entityType, entityId, page, refresh]);
  if (!allowed) return null;
  return <section className="record-history" aria-label="Change history">
    <h3>Change history</h3>
    {error && <p role="alert" className="error-message">{error}</p>}
    {rows === null ? <p className="muted">Loading…</p> : rows.length === 0 ? <p className="muted">No changes recorded yet. Records loaded from files before 22 Dec 2026 start their history at their first change.</p>
      : <ol className="record-history-list">{rows.map(r => <li key={String(r.id)}>
        <span className="record-history-when">{formatDateTime(r.created_at)}</span>
        <span className="record-history-what"><strong>{auditAction(r.action)}</strong><span className="record-history-who"><AuditActor item={r}/></span></span>
        <AuditDetails item={r}/></li>)}</ol>}
    {total > 25 && <div className="pagination"><button type="button" className="button-secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>Newer</button>
      <span>Page {page} of {Math.ceil(total / 25)}</span><button type="button" className="button-secondary" disabled={page * 25 >= total} onClick={() => setPage(page + 1)}>Older</button></div>}
  </section>;
}
