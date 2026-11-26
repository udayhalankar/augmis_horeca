"use client";
import {FormDialogFrame,DialogForm} from "../ui/form-dialog";
import {TableHeader} from '@/components/ui/table-header';
import {DataTable} from '@/components/ui/data-table';
import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import type { CreditPosition, RepeatProfile, RepeatReminder, ResourceDefinition, SalesSummary } from "@nexahoreca/api-client";
import { createCommandIssuer } from "@nexahoreca/shared";
import { api } from "@/lib/api";
import { useSession } from "@/components/session-provider";
import { ErrorMessage } from "@/components/masters/master-workspace";
import { defaults, SchemaFields, title } from "@/components/masters/schema-form";
import type { SalesKind } from "./sales-workspace";

export function SalesAdministration({ section, catalog, today, onOpen }: { section: string; catalog: ResourceDefinition[]; today: string; onOpen: (kind: SalesKind, id: string) => Promise<void> }) {
  const { user } = useSession(); const definition = catalog.find((r) => r.key === section);
  const [positions, setPositions] = useState<CreditPosition[]>([]); const [profiles, setProfiles] = useState<RepeatProfile[]>([]);
  const [reminders, setReminders] = useState<RepeatReminder[]>([]); const [inbox, setInbox] = useState<{ quotations: SalesSummary[]; orders: SalesSummary[] }>({ quotations: [], orders: [] });
  const [editing, setEditing] = useState(false); const [id, setId] = useState<string | null>(null); const [values, setValues] = useState<Record<string, unknown>>({});
  const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false); const [notice, setNotice] = useState(""); const [refresh, setRefresh] = useState(0);
  const [dismiss, setDismiss] = useState<RepeatReminder | null>(null); const [note, setNote] = useState("");
  const issuer = useRef(createCommandIssuer(() => crypto.randomUUID()));
  useEffect(() => {
    const request = section === "credit-positions" ? api.salesPositions().then(setPositions) : section === "repeat-profiles" ? api.salesRepeatProfiles().then(setProfiles) : section === "reminders" ? api.salesReminders().then(setReminders) : api.salesApprovals().then(setInbox);
    void request.catch(setError);
  }, [section, refresh]);
  function edit(row?: CreditPosition | RepeatProfile) {
    if (!definition || (!row && section === "credit-positions" && !today)) return; setError(null); setNotice(""); setId(row?.id || null); issuer.current.acknowledge();
    const initial = defaults(definition.schema) as Record<string, unknown>;
    const fields = definition.schema.properties || {};
    const selected = row ? Object.fromEntries(Object.entries(row).filter(([key]) => key in fields || key === "version")) : {};
    if ("covered_orders" in selected) selected.covered_orders = (selected.covered_orders as CreditPosition["covered_orders"]).map((r) => ({ order_id: r.order_id, accounted_amount: r.accounted_amount }));
    setValues({ ...initial, as_of_date: today, ...selected }); setEditing(true);
  }
  async function save(e: FormEvent) {
    e.preventDefault(); if (!definition) return; setBusy(true); setError(null);
    try {
      const body = Object.fromEntries(Object.entries(values).filter(([key]) => key in (definition.schema.properties || {}) || key === "version"));
      const command_id = issuer.current.issue(`${section}/${id || "create"}`, body);
      if (section === "credit-positions") await api.salesSavePosition({ ...body, command_id });
      else await api.salesSaveRepeatProfile({ ...body, command_id }, id || undefined);
      issuer.current.acknowledge(); setEditing(false); setRefresh((r) => r+1); setNotice("Configuration saved and audited.");
    } catch (e) { setError(e); } finally { setBusy(false); }
  }
  async function generate() {
    setBusy(true); setError(null);
    try { const result = await api.salesGenerateReminders(issuer.current.issue("generate", {})); issuer.current.acknowledge(); setNotice(`Created ${result.created} CRM repeat-order tasks; reassigned ${result.reassigned}.`); setRefresh((r) => r+1); }
    catch (e) { setError(e); } finally { setBusy(false); }
  }
  return <>{!editing&&!dismiss&&<ErrorMessage error={error} />}{notice && <p role="status" className="success-notice">{notice}</p>}
    {section === "approvals" && <section className="panel"><h2>Sales approval inbox</h2><p>Commercial and credit decisions use the current document version. Approvers cannot review their own documents.</p>{([['quotations', inbox.quotations], ['orders', inbox.orders]] as const).map(([kind, rows]) => <div key={kind}><h3>{title(kind)}</h3>{rows.length === 0 && <p className="muted">No reviews waiting for your role.</p>}{rows.map((row) => <article className="sales-inbox-row" key={row.id}><div><strong>{row.code} · {row.customer_name}</strong><small>{title(row.status)} · {row.currency} {row.total_amount}</small></div><button className="button-secondary" onClick={() => void onOpen(kind, row.id)}>Review document</button></article>)}</div>)}</section>}
    {definition && <section className="panel"><TableHeader title={definition.title} actions={definition.can_manage && <button disabled={section === "credit-positions" && !today} onClick={() => edit()}>{section === "credit-positions" ? "Verify credit position" : "Add repeat profile"}</button>}/>{section === "credit-positions" ? <p>Finance verifies a dated outstanding/overdue position and its source reference. Accounted order amounts move exposure out of unbilled orders without counting it twice. This does not post an invoice or receipt.</p> : <p>Cycle days may be entered explicitly or estimated from distinct historical order dates. Only credit-released orders contribute; two distinct dates are needed for an estimate.</p>}
    {editing&&<FormDialogFrame title={section==="credit-positions"?"Verify credit position":"Repeat-order profile"} onClose={()=>setEditing(false)} busy={busy} feedback={<ErrorMessage error={error}/>}><DialogForm className="master-form" onSubmit={(e) => void save(e)} footer={<><div className="form-actions"><button type="submit" disabled={busy}>{section === "credit-positions" ? "Save verified position" : "Save repeat profile"}</button><button type="button" className="button-secondary" disabled={busy} onClick={() => setEditing(false)}>Back to list</button></div></>}><SchemaFields schema={definition.schema} value={values} onChange={setValues} disabled={busy} /></DialogForm></FormDialogFrame>}<DataTable><thead>{section === "credit-positions" ? <tr><th>Customer</th><th>As of</th><th>Outstanding</th><th>Overdue</th><th>Reference</th><th /></tr> : <tr><th>Customer / product</th><th>Last accepted order</th><th>Cycle</th><th>Expected reorder</th><th>Reminder</th><th /></tr>}</thead><tbody>{section === "credit-positions" ? positions.map((row) => <tr key={row.id}><td>{row.customer_name}</td><td>{row.as_of_date}</td><td>{row.currency} {row.outstanding}</td><td>{row.overdue}</td><td>{row.source_reference}</td><td>{definition.can_manage && <button className="button-text" onClick={() => edit(row)}>Update position</button>}</td></tr>) : profiles.map((row) => <tr key={row.id}><td><strong>{row.customer_name}</strong><small>{row.product_name} · {row.is_active ? "Active" : "Inactive"}</small></td><td>{row.last_order_code || "—"}<small>{row.last_order_date}</small></td><td>{row.estimated_cycle_days == null ? "More history needed" : `${row.estimated_cycle_days} days`}<small>{title(row.cycle_source)}</small></td><td>{row.expected_reorder_date || "—"}</td><td>{row.reminder_date || "—"}</td><td>{definition.can_manage && <button className="button-text" onClick={() => edit(row)}>Edit profile</button>}</td></tr>)}</tbody></DataTable>{(section === "credit-positions" ? positions : profiles).length === 0 && <p>No records yet.</p>}</section>}
    {section === "reminders" && <section className="panel"><div className="editor-heading"><h2>Repeat-order reminders</h2>{user?.permissions.includes("sales.write") && <button disabled={busy} onClick={() => void generate()}>Generate due reminders</button>}</div><p>Due reminders create assigned repeat-order calls in <Link href="/crm">CRM daily work plans</Link>. The API also checks automatically every five minutes while running.</p><DataTable><thead><tr><th>Account / product</th><th>Expected reorder</th><th>Reminder due</th><th>Status</th><th /></tr></thead><tbody>{reminders.map((row) => <tr key={row.id}><td>{row.customer_name}<small>{row.product_name}</small></td><td>{row.expected_reorder_date}</td><td>{row.reminder_date}</td><td>{title(row.status)}</td><td>{row.status === "pending" && user?.permissions.includes("sales.write") && <button className="button-text" onClick={() => { setDismiss(row); setNote(""); }}>Dismiss reminder</button>}</td></tr>)}</tbody></DataTable>{reminders.length === 0 && <p>No due reminders yet. Set a cycle or collect enough accepted order history first.</p>}{dismiss&&<FormDialogFrame title="Dismiss reminder" onClose={()=>setDismiss(null)} busy={busy} feedback={<ErrorMessage error={error}/>}><DialogForm className="master-form" onSubmit={(e) => { e.preventDefault(); setBusy(true); const body = { version: dismiss.version, note }; void api.salesDismissReminder(dismiss.id, { ...body, command_id: issuer.current.issue(`dismiss/${dismiss.id}`, body) }).then(() => { issuer.current.acknowledge(); setDismiss(null); setRefresh((r) => r+1); }).catch(setError).finally(() => setBusy(false)); }} footer={<><button type="submit" disabled={busy}>Confirm dismissal</button></>}><label>Dismissal reason<input aria-label="Dismissal reason" required value={note} onChange={(e) => setNote(e.target.value)} /></label></DialogForm></FormDialogFrame>}</section>}
  </>;
}
