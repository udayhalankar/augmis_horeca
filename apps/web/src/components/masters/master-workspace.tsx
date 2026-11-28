"use client";
import {RelatedDocuments} from '@/components/documents/related-documents';
import {FormDialogFrame,DialogForm} from "../ui/form-dialog";

import {TableHeader} from '@/components/ui/table-header';
import {DataTable} from '@/components/ui/data-table';
import Link from "next/link";
import { useEffect, useState } from "react";
import { ApiError, type Attachment, type MasterRecord, type Page, type ResourceDefinition } from "@nexahoreca/api-client";
import { api } from "@/lib/api";
import { useSession } from "@/components/session-provider";
import { defaults, SchemaFields } from "./schema-form";

export function ErrorMessage({ error }: { error: unknown }) {
  if (!error) return null;
  return <div className="form-error" role="alert"><strong>{error instanceof Error ? error.message : String(error)}</strong>{error instanceof ApiError && error.fields?.map((field) => <p key={field.field}>{field.field.replace(/^body\./, "").replaceAll("_", " ")}: {field.message}</p>)}</div>;
}

function ProductFiles({ productId, canManage }: { productId: string; canManage: boolean }) {
  const [files, setFiles] = useState<Attachment[]>([]);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => { let active = true; void api.productFiles(productId).then((data) => { if (active) setFiles(data); }).catch((e: unknown) => { if (active) setError(e); }); return () => { active = false; }; }, [productId, revision]);
  return <section className="panel attachments"><h2>Images & documents</h2><p className="muted">PNG, JPEG, WEBP, PDF or text • up to 10 MB each</p><ErrorMessage error={error} />
    <ul className="file-list">{files.map((file) => <li key={file.id}><a href={`/api/masters/products/${productId}/files/${file.id}`} download>{file.filename}</a><span>{Math.ceil(file.size_bytes / 1024)} KB</span>{canManage && <button type="button" className="button-text danger" disabled={busy} onClick={() => { setBusy(true); void api.request(`/masters/products/${productId}/files/${file.id}`, "DELETE").then(() => { setError(null); setRevision((r) => r + 1); }).catch(setError).finally(() => setBusy(false)); }}>Remove</button>}</li>)}</ul>
    {!files.length && <p className="muted">No files attached.</p>}
    {canManage && <label className="upload-label">{busy ? "Uploading…" : "Attach a file"}<input aria-label="Attach product file" type="file" accept=".png,.jpg,.jpeg,.webp,.pdf,.txt" disabled={busy} onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ""; if (!file) return; setBusy(true); void api.uploadProductFile(productId, file, file.name).then(() => { setError(null); setRevision((r) => r + 1); }).catch(setError).finally(() => setBusy(false)); }} /></label>}
  </section>;
}

export function MasterWorkspace({ resourceKey }: { resourceKey?: string }) {
  const { user } = useSession();
  const [catalog, setCatalog] = useState<ResourceDefinition[] | null>(null);
  const [result, setResult] = useState<Page<MasterRecord> | null>(null);
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [revision, setRevision] = useState(0);
  const [editing, setEditing] = useState(false);
  const [record, setRecord] = useState<MasterRecord | null>(null);
  const [values, setValues] = useState<Record<string, unknown>>({});
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [bankAccount, setBankAccount] = useState("");
  const resource = catalog?.find((r) => r.key === resourceKey);
  useEffect(() => { let active = true; void api.masterCatalog().then((data) => { if (active) setCatalog(data); }).catch((e: unknown) => { if (active) setError(e); }); return () => { active = false; }; }, []);
  useEffect(() => {
    if (!resourceKey) return;
    let active = true;
    const params = new URLSearchParams({ q: query, page: String(page) });
    if (status) params.set("active", status);
    void api.masterList(resourceKey, params.toString()).then((data) => { if (active) { setResult(data); setError(null); } }).catch((e: unknown) => { if (active) setError(e); });
    return () => { active = false; };
  }, [resourceKey, query, page, status, revision]);
  async function open(id: string) {
    if (!resourceKey) return;
    setBusy(true); setError(null); setNotice(""); setBankAccount("");
    try { const data = await api.masterGet(resourceKey, id); setRecord(data); setValues(data.values); setEditing(true); }
    catch (e) { setError(e); } finally { setBusy(false); }
  }
  async function save(e: React.FormEvent) {
    e.preventDefault(); if (!resource) return;
    setBusy(true); setError(null); setNotice("");
    try { const saved = await api.masterSave(resource.key, values, record?.id); setRecord(saved); setValues(saved.values); setNotice(`${resource.title.replace(/ies$/, "y").replace(/s$/, "")} saved.`); setRevision((r) => r + 1); }
    catch (e) { setError(e); } finally { setBusy(false); }
  }
  if (!catalog) return <><p>Loading master data…</p><ErrorMessage error={error} /></>;
  if (!resourceKey) return <><div className="page-heading"><div><p className="eyebrow">SHARED BUSINESS RECORDS</p><h1>Master Data</h1><p className="muted">One catalogue for sales, procurement, warehouse, finance and mobile workflows.</p></div></div><ErrorMessage error={error} />{["products", "customers", "suppliers", "warehouses", "supporting", "logistics"].map((group) => { const items = catalog.filter((r) => r.group === group); return items.length ? <section key={group} className="master-group"><h2>{group.charAt(0).toUpperCase() + group.slice(1)}</h2><div className="master-cards">{items.map((item) => <Link className="panel master-card" key={item.key} href={`/masters/${item.key}`}><span className="master-card-icon">{item.title.charAt(0)}</span><strong>{item.title}</strong><small>{item.can_manage ? "View & manage" : "View records"}<span aria-hidden="true"> →</span></small></Link>)}</div></section> : null; })}</>;
  if (!resource) return <section className="panel"><h1>Master unavailable</h1><p>You do not have access to this master.</p><Link href="/masters">Back to Master Data</Link></section>;
  return <>
    <div className="page-heading"><div><Link href="/masters" className="back-link">← Master Data</Link><h1>{resource.title}</h1><p className="muted">{result?.total ?? "…"} shared records • {resource.can_manage ? "Manage your company’s master data" : "Read access"}</p></div></div>
    {!editing&&<><ErrorMessage error={error} />{notice && <p className="success-notice" role="status">{notice}</p>}</>}
    {editing && <FormDialogFrame title={record ? `Record: ${String(record.values.code)}` : `New ${resource.title.replace(/ies$/, "y").replace(/s$/, "")}`} onClose={()=>{setEditing(false);setError(null);}} busy={busy} feedback={<><ErrorMessage error={error}/>{notice&&<p className="success-notice" role="status">{notice}</p>}</>}>
      {record&&['products','customers','suppliers'].includes(resource.key)&&<RelatedDocuments entity={resource.key==='products'?'product':resource.key==='customers'?'customer':'supplier'} id={record.id}/>}
      <DialogForm className="panel master-form" onSubmit={(e) => void save(e)} footer={<><div className="form-actions">{resource.can_manage && <button disabled={busy} type="submit">{busy ? "Saving…" : "Save record"}</button>}{record && <button type="button" className="button-secondary" disabled={busy} onClick={() => void open(record.id)}>Reload record</button>}<button type="button" className="button-text" onClick={() => { setEditing(false); setError(null); }}>Close</button></div></>}><div className="editor-heading"><h2>{record ? `${resource.can_manage ? "Edit" : "View"} ${String(record.values.code)}` : "New record"}</h2><button type="button" className="button-secondary" onClick={() => { setEditing(false); setError(null); setNotice(""); }}>Back to list</button></div>
        {record?.bank_account_masked && <div className="saved-bank"><span>Saved bank account: <strong>{bankAccount || record.bank_account_masked}</strong></span><button type="button" className="button-text" onClick={() => {
          if (bankAccount) { setBankAccount(""); return; }
          void api.request<{ bank_account: string }>(`/masters/suppliers/${record.id}/bank-account`).then((data) => setBankAccount(data.bank_account)).catch(setError);
        }}>{bankAccount ? "Hide account" : "Reveal account"}</button></div>}
        <SchemaFields schema={resource.schema} value={values} onChange={setValues} disabled={busy || !resource.can_manage} editing={Boolean(record)} canEditBank={user?.permissions.includes("masters.supplier_bank.manage")} />
        
      </DialogForm>{resource.key === "products" && record && <ProductFiles productId={record.id} canManage={resource.can_manage} />}
    </FormDialogFrame>}<section className="panel table-panel"><TableHeader title={`${resource.title} records`} actions={resource.can_manage && <button className="button-primary" disabled={busy} onClick={() => { setRecord(null); setValues(defaults(resource.schema) as Record<string, unknown>); setEditing(true); setError(null); setNotice(""); }}>+ Add {resource.title.replace(/ies$/, "y").replace(/s$/, "")}</button>}/><form className="list-toolbar" onSubmit={(e) => { e.preventDefault(); setQuery(search); setPage(1); }}><input aria-label="Search records" placeholder="Search by code or name…" value={search} onChange={(e) => setSearch(e.target.value)} /><button type="submit" className="button-secondary">Search</button><select aria-label="Filter active status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}><option value="">All records</option><option value="true">Active</option><option value="false">Inactive</option></select></form>
      <DataTable><thead><tr><th>Code</th><th>Name</th><th>Status</th><th>Updated</th><th /></tr></thead><tbody>{result?.items.map((item) => <tr key={item.id}><td className="monospace">{String(item.values.code)}</td><td><strong>{String(item.values.name)}</strong>{Boolean(item.values.legal_name) && <small>{String(item.values.legal_name)}</small>}</td><td><span className={`badge ${!item.values.is_active || item.values.status === "blocked" ? "warning" : ""}`}>{!item.values.is_active ? "Inactive" : String(item.values.status || "Active")}</span></td><td>{new Date(item.updated_at).toLocaleDateString()}</td><td><button className="button-text" disabled={busy} onClick={() => void open(item.id)}>{resource.can_manage ? "Edit" : "View"}</button></td></tr>)}</tbody></DataTable>
      {result?.items.length === 0 && <div className="empty-records"><h2>No records found</h2><p>Add your first {resource.title.toLowerCase().replace(/ies$/, "y").replace(/s$/, "")} or adjust the search.</p></div>}
      <div className="pagination"><button className="button-secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page} • {result?.total ?? 0} records</span><button className="button-secondary" disabled={!result || page * result.page_size >= result.total} onClick={() => setPage(page + 1)}>Next</button></div>
    </section>
  </>;
}
