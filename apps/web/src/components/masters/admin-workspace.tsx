"use client";
import {FormDialogFrame,DialogForm,FormDialog} from '@/components/ui/form-dialog';
import {AccessDirectory} from './access-directory';
import {AuditActor,AuditDetails,auditEntity} from './audit-details';
import {auditAction} from '@nexahoreca/shared';
import {TableHeader} from '@/components/ui/table-header';
import {DataTable} from '@/components/ui/data-table';
import Link from "next/link";
import { useEffect, useState } from "react";
import type { AdminRecord, Page, ResourceDefinition } from "@nexahoreca/api-client";
import { api } from "@/lib/api";
import { useSession } from "@/components/session-provider";
import { defaults, SchemaFields } from "./schema-form";
import { ErrorMessage } from "./master-workspace";

function formValues(record: Record<string, unknown>, definition: ResourceDefinition) {
  return Object.fromEntries(Object.keys(definition.schema.properties || {}).map((key) => [key, record[key] ?? defaults(definition.schema.properties![key], definition.schema)]));
}

export function AdminWorkspace({ section }: { section?: string }) {
  const { reload,user } = useSession();
  const [catalog, setCatalog] = useState<ResourceDefinition[] | null>(null);
  const [rows, setRows] = useState<AdminRecord[]>([]);
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [revision, setRevision] = useState(0);
  const [record, setRecord] = useState<AdminRecord | null>(null);
  const [editing, setEditing] = useState(false);
  const [values, setValues] = useState<Record<string, unknown>>({});
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const definition = catalog?.find((r) => r.key === section);
  useEffect(() => { let active = true; void api.request<ResourceDefinition[]>("/admin/catalog").then((data) => { if (active) setCatalog(data); }).catch((e: unknown) => { if (active) setError(e); }); return () => { active = false; }; }, []);
  useEffect(() => {
    if (!section || (!definition && section !== "audit")) return;
    let active = true;
    const params = new URLSearchParams({ q: query, page: String(page) });
    void api.request<AdminRecord[] | Page<AdminRecord> | AdminRecord>(`/admin/${section}?${params}`).then((data) => {
      if (!active) return;
      if (section === "settings" && definition) { const settings = data as AdminRecord; setRecord(settings); setValues(formValues(settings, definition)); setEditing(true); }
      else if (Array.isArray(data)) { setRows(data); setTotal(data.length); }
      else { const result = data as Page<AdminRecord>; setRows(result.items); setTotal(result.total); }
      setError(null);
    }).catch((e: unknown) => { if (active) setError(e); });
    return () => { active = false; };
  }, [section, definition, page, query, revision]);
  function open(item: AdminRecord) {
    if (!definition) return;
    setRecord(item); setValues(formValues(item, definition)); setEditing(true); setError(null); setNotice("");
  }
  async function save(e: React.FormEvent) {
    e.preventDefault(); if (!definition) return;
    setBusy(true); setError(null); setNotice("");
    const payload = { ...values };
    if (section === "users" && !payload.password) payload.password = null;
    try {
      const saved = await api.request<AdminRecord>(`/admin/${section}${record?.id && section !== "settings" ? `/${record.id}` : ""}`, record || section === "settings" ? "PUT" : "POST", payload);
      setRecord(saved); setValues(formValues(saved, definition)); setNotice("Changes saved."); setRevision((r) => r + 1);
      if (section === "settings") await reload(true);
    } catch (e) { setError(e); } finally { setBusy(false); }
  }
  if (!catalog) return <><p>Loading administration…</p><ErrorMessage error={error} /></>;
  if (!section) return <><div className="page-heading"><div><p className="eyebrow">COMPANY CONTROLS</p><h1>Administration</h1><p className="muted">Manage access, company settings, financial years and document numbering.</p></div></div><ErrorMessage error={error} /><div className="master-cards">{catalog.map((item) => <Link href={`/admin/${item.key}`} className="panel master-card" key={item.key}><span className="master-card-icon">{item.title.charAt(0)}</span><strong>{item.title}</strong><small>{item.can_manage ? "View & manage" : "Read access"} →</small></Link>)}{user?.permissions.includes("platform.users.view")&&<Link href="/admin/organisation" className="panel master-card"><span className="master-card-icon">🏢</span><strong>Organisation & positions</strong><small>Units, positions & dated assignments →</small></Link>}<Link href="/admin/security" className="panel master-card"><span className="master-card-icon">✓</span><strong>Security & sessions</strong><small>Password policy & signed-in devices →</small></Link>{user?.permissions.includes("events.view")&&<Link href="/events" className="panel master-card"><span className="master-card-icon">⇄</span><strong>Business events</strong><small>Automatic handoffs, prerequisites & retries →</small></Link>}{user?.permissions.includes("platform.audit.view")&&<Link href="/admin/audit" className="panel master-card"><span className="master-card-icon">↺</span><strong>Audit history</strong><small>Changes, actors & before/after values →</small></Link>}</div></>;
  if (!definition && section !== "audit") return <section className="panel"><h1>Administration unavailable</h1><p>You do not have permission to access this area.</p><Link href="/admin">Back to administration</Link></section>;
  const canEdit = Boolean(definition?.can_manage && !(section === "roles" && record?.system));
  const addAllowed = definition?.can_manage && ["users", "roles", "financial-years"].includes(section);
  const editor = (editing&&definition&&((section==="users"||section==="roles")?<FormDialog title={(canEdit?(record?"Edit ":"New "):"View ")+(section==="users"?"user":"role")} onClose={()=>{setEditing(false);setError(null);}} onSubmit={event=>void save(event)} busy={busy} canSubmit={canEdit} submitLabel="Save changes" cancelLabel={canEdit?"Cancel":"Close"} feedback={<><ErrorMessage error={error}/>{notice&&<p className="success-notice" role="status">{notice}</p>}</>}>
      {section==="users"&&<p className="muted">New users need an initial password of at least 15 characters. Leave the password blank when editing to keep it. Setting a password revokes existing sessions.</p>}
      {section==="roles"&&Boolean(record?.system)&&<p className="muted">This system role is read only. Create a company role to customize access.</p>}
      <SchemaFields schema={definition.schema} value={values} onChange={setValues} disabled={!canEdit||busy} editing={Boolean(record)}/>
    </FormDialog>:<FormDialogFrame inline={section==="settings"} title={record?"Administration record":"New administration record"} onClose={()=>{setEditing(false);setError(null);}} busy={busy} feedback={<><ErrorMessage error={error}/>{notice&&<p className="success-notice" role="status">{notice}</p>}</>}><DialogForm className="panel master-form" onSubmit={(e) => void save(e)} footer={<><div className="form-actions">{canEdit && <button type="submit" disabled={busy}>{busy ? "Saving…" : "Save changes"}</button>}{section !== "settings" && <button type="button" className="button-text" onClick={() => { setEditing(false); setError(null); }}>Close</button>}</div></>}><div className="editor-heading"><h2>{section === "settings" ? "Company profile & tax configuration" : record ? String(record.full_name || record.name || record.document_type) : "New record"}</h2>{section !== "settings" && <button type="button" className="button-secondary" onClick={() => { setEditing(false); setError(null); }}>Back to list</button>}</div>
      {section === "users" && <p className="muted">New users need an initial password of at least 15 characters. Leave the password blank when editing to keep it. Setting a password revokes existing sessions.</p>}
      {section === "roles" && Boolean(record?.system) && <p className="muted">This system role is read only. Create a company role to customize access.</p>}
      <SchemaFields schema={definition.schema} value={values} onChange={setValues} disabled={!canEdit || busy} editing={Boolean(record)} />
      
    </DialogForm></FormDialogFrame>));
  if ((section === "users" || section === "roles") && definition) return <AccessDirectory section={section} catalog={catalog} definition={definition} rows={rows} total={total} page={page} query={query} search={search} company={user?.company_name || "Company"}
    onSearch={setSearch} onSubmitSearch={()=>{setQuery(search);setPage(1);}} onPage={setPage} onOpen={open}
    onAdd={()=>{setRecord(null);setValues(defaults(definition.schema) as Record<string,unknown>);setEditing(true);setError(null);setNotice("");}}
    feedback={!editing&&<><ErrorMessage error={error}/>{notice&&<p className="success-notice" role="status">{notice}</p>}</>}>{editor}</AccessDirectory>;
  return <>
    <div className="page-heading"><div><Link className="back-link" href="/admin">← Administration</Link><h1>{definition?.title || "Audit history"}</h1><p className="muted">{section === "roles" ? "System roles are managed by the platform. Create company roles with selected permissions." : section === "sequences" ? "Preview the next code and configure prefixes. Numbers are allocated when records are saved." : section === "audit" ? "Company activity and recorded changes, newest first." : "Company-scoped administration."}</p></div></div>
    {(!editing||section==="settings")&&<><ErrorMessage error={error} />{notice && <p className="success-notice" role="status">{notice}</p>}</>}
    {editor}{section!=="settings"&&<section className="panel table-panel"><TableHeader title={`${definition?.title||"Audit history"} records`} actions={addAllowed && <button className="button-primary" onClick={() => { setRecord(null); setValues(defaults(definition.schema) as Record<string, unknown>); setEditing(true); setError(null); setNotice(""); }}>+ Add {section === "users" ? "user" : section === "roles" ? "role" : "financial year"}</button>}/>
      {["users", "audit"].includes(section) && <form className="list-toolbar" onSubmit={(e) => { e.preventDefault(); setQuery(search); setPage(1); }}><input aria-label="Search administration records" value={search} placeholder={section === "audit" ? "Search activity, e.g. updated or login" : "Search name or email"} onChange={(e) => setSearch(e.target.value)} /><button type="submit" className="button-secondary">Search</button></form>}
      <DataTable><thead><tr>{section === "audit" ? <><th>When</th><th>Action / entity</th><th>Actor</th><th>Changes</th></> : section === "sequences" ? <><th>Document</th><th>Next code</th><th>Next value</th><th>Status</th><th /></> : section === "financial-years" ? <><th>Financial year</th><th>From</th><th>To</th><th>Status</th><th /></> : section === "users" ? <><th>Name</th><th>Email</th><th>Roles</th><th>Status</th><th /></> : <><th>Role</th><th>Scope</th><th>Permissions</th><th /></>}</tr></thead><tbody>{rows.map((item) => <tr key={item.id}>{section === "audit" ? <><td>{new Date(String(item.created_at)).toLocaleString()}</td><td><strong>{auditAction(item.action)}</strong><small>{auditEntity(item)}</small></td><td><AuditActor item={item}/></td><td><AuditDetails item={item}/></td></> : section === "sequences" ? <><td>{String(item.document_type).replaceAll("_", " ")}</td><td className="monospace">{String(item.preview)}</td><td>{String(item.next_value)}</td><td>{item.is_active ? "Active" : "Inactive"}</td></> : section === "financial-years" ? <><td><strong>{String(item.name)}</strong></td><td>{String(item.start_date)}</td><td>{String(item.end_date)}</td><td>{item.is_closed ? "Closed" : "Open"}</td></> : section === "users" ? <><td><strong>{String(item.full_name)}</strong></td><td>{String(item.email)}</td><td>{(item.roles as string[]).join(", ")}</td><td><span className={`badge ${item.is_active ? "" : "warning"}`}>{item.is_active ? "Active" : "Inactive"}</span></td></> : <><td><strong>{String(item.name)}</strong><small>{String(item.code)}</small></td><td>{item.system ? "System" : "Company"}</td><td><details><summary>{(item.permissions as string[]).length} permissions</summary><div className="permission-list">{(item.permissions as string[]).map((p) => <span className="badge" key={p}>{p}</span>)}</div></details></td></>}{section !== "audit" && <td><button className="button-text" onClick={() => open(item)}>{definition?.can_manage && !(section === "roles" && item.system) ? "Edit" : "View"}</button></td>}</tr>)}</tbody></DataTable>
      {rows.length === 0 && <div className="empty-records"><h2>No records found</h2><p>New records will appear here.</p></div>}
      {["users", "audit"].includes(section) && <div className="pagination"><button className="button-secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page} • {total} records</span><button className="button-secondary" disabled={page * 25 >= total} onClick={() => setPage(page + 1)}>Next</button></div>}
    </section>}
  </>;
}
