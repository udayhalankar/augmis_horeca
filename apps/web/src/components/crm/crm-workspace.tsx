"use client";
import {readable} from '@/lib/format';
import {FormDialogFrame,DialogForm} from "../ui/form-dialog";
import {TableHeader} from '@/components/ui/table-header';
import {DataTable} from '@/components/ui/data-table';
import {WorkspaceTabs} from '@/components/ui/workspace-tabs';
import { useEffect, useState, type FormEvent } from "react";
import type { CRMRecord, Page, ResourceDefinition } from "@nexahoreca/api-client";
import { api } from "@/lib/api";
import { useSession } from "@/components/session-provider";
import { ErrorMessage } from "@/components/masters/master-workspace";
import { defaults, SchemaFields } from "@/components/masters/schema-form";
import { PricingCalculator } from "@/components/pricing/pricing-calculator";
import { Dashboard, DirectoryImport, VisitPolicy } from "./management";
import {BusinessDiscovery} from "./discovery";
import { FieldDay } from "./field-day";
import { RecordDetail } from "./record-detail";

export const descriptions: Record<string, string> = {
  prospects: "Build your restaurant directory, qualify prospects and connect converted accounts to Master Data.",
  allocations: "Allocate shared territories to executives. Reassign individual prospects from their directory record.",
  locations: "Set customer reference coordinates for GPS visits. Only CRM managers can set these locations.",
  "work-plans": "Sequence visits, follow-ups and repeat-order calls. Route sequence is a visit order; it does not calculate road routes.",
  opportunities: "Track qualified demand through proposal, negotiation and won/lost stages. Values are estimates, not posted sales.",
  samples: "Quantities use product base UOM. Cost comes from the product master; stock posting belongs to Warehouse.",
  expenses: "Attach receipts, submit claims and track manager approval. Another manager must approve your own claims.",
  targets: "Set executive or territory targets. CRM supplies visits and new accounts; financial actuals await Sales/Finance.",
  attendance: "Server-timed attendance, start/end GPS and working hours.", visits: "GPS check-ins validated against manager-set coordinates, with notes, outcomes and follow-ups.",
};
export function text(value: unknown) { return value == null || value === "" ? "—" : typeof value === "object" ? readable(value) : String(value); }

export function CRMWorkspace() {
  const { user } = useSession();
  const [section, setSection] = useState("dashboard");
  const [catalog, setCatalog] = useState<ResourceDefinition[]>([]);
  const [result, setResult] = useState<Page<CRMRecord> | null>(null);
  const [record, setRecord] = useState<CRMRecord | null>(null);
  const [values, setValues] = useState<Record<string, unknown>>({});
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState(""); const [busy, setBusy] = useState(false);
  const [search, setSearch] = useState(""); const [query, setQuery] = useState("");
  const [date, setDate] = useState(""); const [page, setPage] = useState(1); const [refresh, setRefresh] = useState(0);
  const manager = user?.permissions.includes("crm.manage"); const write = user?.permissions.includes("crm.write");
  const resource = catalog.find((r) => r.key === section);
  useEffect(() => { void api.crmCatalog().then(setCatalog).catch(setError); }, []);
  useEffect(() => {
    let active = true;
    if (resource) void api.crmList(section, new URLSearchParams({ q: query, page: String(page), ...(date ? { work_date: date } : {}) }).toString()).then((r) => { if (active) setResult(r); }).catch((e: unknown) => { if (active) setError(e); });
    return () => { active = false; };
  }, [resource, section, query, page, date, refresh]);
  function navigate(key: string) { setSection(key); setRecord(null); setEditing(false); setError(null); setNotice(""); setSearch(""); setQuery(""); setDate(""); setPage(1); setResult(null); }
  async function open(id: string) { setBusy(true); setError(null); try { const item = await api.crmGet(section, id); setRecord(item); setValues(item.values); setEditing(true); } catch (e) { setError(e); } finally { setBusy(false); } }
  function create(key = section, initial: Record<string, unknown> = {}) {
    const definition = catalog.find((r) => r.key === key); if (!definition) return;
    navigate(key); setValues({ ...defaults(definition.schema) as Record<string, unknown>, ...initial }); setEditing(true);
  }
  async function save(e: FormEvent) {
    e.preventDefault(); if (!resource) return; setBusy(true); setError(null);
    try {
      const allowed = Object.keys(resource.schema.properties || {});
      const item = await api.crmSave(section, Object.fromEntries(Object.entries(values).filter(([key]) => allowed.includes(key))), record?.id);
      setRecord(item); setValues(item.values); setNotice("CRM record saved."); setRefresh((r) => r+1);
    } catch (e) { setError(e); } finally { setBusy(false); }
  }
  const canEdit = resource?.can_manage && !(section === "prospects" && record?.facts.status === "converted") && !(section === "expenses" && record && !["draft", "rejected"].includes(String(record.facts.status)));
  const tabs = [["dashboard", "Overview"], ["field", "My field day"], ["discovery","Discover nearby businesses"], ...catalog.map((r) => [r.key, r.title]), ...(manager ? [["import", "CSV import"], ["policy", "Visit settings"]] : []), ...(user?.permissions.includes("pricing.view") ? [["pricing", "Price enquiry"]] : [])];
  return <div className="crm-workspace"><div className="page-heading"><div><p className="eyebrow">CRM & FIELD SALES</p><h1>{resource?.title || ({ dashboard: manager ? "CRM manager dashboard" : "My sales workspace", field: "My field day", import: "Restaurant directory import", pricing: "CRM price enquiry", policy: "Visit verification settings" }[section])}</h1><p className="muted">{resource ? descriptions[section] : "Manage prospects, visits and opportunities using shared company data."}</p></div></div>
    <WorkspaceTabs label="CRM navigation" items={tabs.map(([key,label])=>({key,label}))} value={section} onChange={navigate} disabled={false}>
    {!editing&&<><ErrorMessage error={error} />{notice && <p className="success-notice" role="status">{notice}</p>}</>}
    {section === "dashboard" && <Dashboard />}{section === "field" && <FieldDay key={user?.id} canWrite={!!write} />}
    {section === "discovery" && <BusinessDiscovery/>}{section === "pricing" && <PricingCalculator scope="crm" />}{section === "policy" && <VisitPolicy />}{section === "import" && <DirectoryImport />}
    {resource&&<>{editing&&<FormDialogFrame title={record?"CRM record details":"New CRM record"} onClose={()=>{setEditing(false);setRecord(null);setError(null);}} busy={busy} feedback={<><ErrorMessage error={error}/>{notice&&<p className="success-notice" role="status">{notice}</p>}</>}><DialogForm className="panel master-form" onSubmit={(e) => void save(e)} footer={<>{canEdit && <button disabled={busy} type="submit">{busy ? "Saving…" : "Save CRM record"}</button>}{record && <button className="button-secondary" type="button" onClick={() => void open(record.id)} disabled={busy}>Reload record</button>}</>}><div className="editor-heading"><h2>{record ? "CRM record" : "New CRM record"}</h2><button type="button" className="button-secondary" onClick={() => { setEditing(false); setRecord(null); }}>Back to list</button></div><SchemaFields schema={resource.schema} value={values} onChange={setValues} disabled={!canEdit || busy} /></DialogForm>{record && <RecordDetail key={record.id+record.updated_at+record.values.version} section={section} record={record} onRemoved={() => { navigate(section); setRefresh((r) => r+1); }} manager={!!manager} canWrite={!!write} onChange={(r) => { setRecord(r); setValues(r.values); setRefresh((x) => x+1); }} onCreate={(key) => create(key, { prospect_id: section === "prospects" ? record.id : record.values.prospect_id, customer_id: record.values.customer_id || null, executive_id: record.values.executive_id })} />}</FormDialogFrame>}<section className="panel table-panel"><TableHeader title={`${resource.title} records`} actions={resource?.can_manage && <button className="button-primary" onClick={() => create()}>+ Add record</button>}/><form className="list-toolbar" onSubmit={(e) => { e.preventDefault(); setQuery(search); setPage(1); }}><input aria-label="Search CRM records" placeholder="Search CRM records…" value={search} onChange={(e) => setSearch(e.target.value)} /><button type="submit" className="button-secondary">Search</button>{["work-plans", "attendance"].includes(section) && <input type="date" aria-label="Filter work date" value={date} onChange={(e) => { setDate(e.target.value); setPage(1); }} />}</form><DataTable><thead><tr><th>Record / account</th><th>Executive</th><th>Progress</th><th>Details</th><th /></tr></thead><tbody>{result?.items.map((row) => <tr key={row.id}><td><strong>{text(row.values.name || row.values.title || row.values.description || row.labels.customer_id || row.labels.prospect_id || row.facts.work_date || section)}</strong>{row.labels.prospect_id && <small>{row.labels.prospect_id}</small>}{row.labels.customer_id && <small>{row.labels.customer_id}</small>}</td><td>{row.labels.executive_id}</td><td><span className="badge">{text(row.facts.status || row.values.status || row.values.stage || row.values.outcome || row.facts.outcome || (row.facts.ended_at ? "Ended" : row.facts.started_at ? "In progress" : row.values.scope))}</span>{row.facts.score !== undefined && <small>Prospect score {text(row.facts.score)} / 100</small>}</td><td>{section === "work-plans" ? <>{text(row.values.work_date)}<small>#{text(row.values.route_sequence)} · {text(row.values.kind)}</small></> : section === "opportunities" ? text(row.values.expected_value) : section === "expenses" ? text(row.values.amount) : section === "samples" ? <>{text(row.values.quantity)} base units<small>Cost {text(row.facts.sample_cost)}</small></> : section === "targets" ? <>{text(row.values.starts_on)}<small>to {text(row.values.ends_on)}</small></> : section === "attendance" ? `${text(row.facts.working_hours)} hours` : text(row.created_at.slice(0,10))}</td><td><button className="button-text" disabled={busy} onClick={() => void open(row.id)}>Open</button></td></tr>)}</tbody></DataTable>{result?.items.length === 0 && <div className="empty-records"><h2>No records yet</h2><p>Add a CRM record or adjust the filters.</p></div>}<div className="pagination"><button className="button-secondary" disabled={page === 1} onClick={() => setPage(page-1)}>Previous</button><span>Page {page} · {result?.total ?? "…"} records</span><button className="button-secondary" disabled={!result || page*25 >= result.total} onClick={() => setPage(page+1)}>Next</button></div></section></>}
  </WorkspaceTabs></div>;
}

