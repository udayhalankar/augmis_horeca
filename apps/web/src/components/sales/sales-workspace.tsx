"use client";
import {CardCarousel} from '@/components/ui/card-carousel';
import {KeyValues} from '@/components/ui/display';
import {TableHeader} from '@/components/ui/table-header';
import {DataTable} from '@/components/ui/data-table';
import {WorkspaceTabs} from '@/components/ui/workspace-tabs';
import { useEffect, useRef, useState, type FormEvent } from "react";
import type { Page, ResourceDefinition, SalesDocument, SalesOverview, SalesSummary, Schema } from "@nexahoreca/api-client";
import { createCommandIssuer, enqueueSalesDraft, synchronizeSalesDrafts, type SalesLocalDraft } from "@nexahoreca/shared";
import { api } from "@/lib/api";
import { useSession } from "@/components/session-provider";
import { ErrorMessage } from "@/components/masters/master-workspace";
import { defaults, SchemaFields, title } from "@/components/masters/schema-form";
import { PricingCalculator } from "@/components/pricing/pricing-calculator";
import { SalesDocumentView } from "./document-view";
import { SalesAdministration } from "./sales-administration";
import { salesDraftStore } from "./draft-store";

export type SalesKind = "quotations" | "orders";
export function newDocumentValues(schema: Schema) { return { ...defaults(schema) as Record<string, unknown>, lines: [{ product_id: "", quantity: "1", uom_id: null, salesperson_discount: "0" }] }; }
export function SalesWorkspace() {
  const { user } = useSession(); const scope = `${user?.company_id}:${user?.id}`;
  const [section, setSection] = useState("overview"); const [catalog, setCatalog] = useState<ResourceDefinition[]>([]);
  const [overview, setOverview] = useState<SalesOverview | null>(null); const [rows, setRows] = useState<Page<SalesSummary> | null>(null);
  const [record, setRecord] = useState<SalesDocument | null>(null); const [historical, setHistorical] = useState(false);
  const [editing, setEditing] = useState(false); const [values, setValues] = useState<Record<string, unknown>>({});
  const [busy, setBusy] = useState(false); const [error, setError] = useState<unknown>(null); const [notice, setNotice] = useState("");
  const [search, setSearch] = useState(""); const [query, setQuery] = useState(""); const [status, setStatus] = useState(""); const [page, setPage] = useState(1); const [refresh, setRefresh] = useState(0);
  const [drafts, setDrafts] = useState<SalesLocalDraft[]>([]);
  const issuer = useRef(createCommandIssuer(() => crypto.randomUUID()));
  const resource = catalog.find((r) => r.key === section); const isDocument = section === "quotations" || section === "orders";
  const canWrite = !!user?.permissions.includes("sales.write");
  useEffect(() => { void api.salesCatalog().then((definitions) => {
    setCatalog(definitions);
    const params = new URLSearchParams(window.location.search); const customer = params.get("customer_id");
    if (params.get("view") === "approvals") setSection("approvals");
    const tabParam = params.get("tab"); if (tabParam) setSection(tabParam);
    const fresh = params.get("new"); if ((fresh === "quotations" || fresh === "orders") && canWrite) { const definition = definitions.find((r) => r.key === fresh); if (definition) { setSection(fresh); setValues(newDocumentValues(definition.schema)); setEditing(true); } }
    const kindParam = params.get("kind"), idParam = params.get("id"); if ((kindParam === "quotations" || kindParam === "orders") && idParam && /^[0-9a-f-]{36}$/.test(idParam)) void api.salesGet(kindParam, idParam).then((item) => { setSection(kindParam); setRecord(item); setValues(item.values); }).catch(setError);
    if (customer && canWrite) { const kind = params.get("kind") === "orders" ? "orders" : "quotations"; const definition = definitions.find((r) => r.key === kind)!; setSection(kind); setValues({ ...newDocumentValues(definition.schema), customer_id: customer, opportunity_id: params.get("opportunity_id"), source: "crm" }); setEditing(true); }
  }).catch(setError); }, [canWrite]);
  useEffect(() => { void api.salesOverview().then(setOverview).catch(setError); }, [refresh]);
  useEffect(() => { let active = true;
    if (isDocument) void api.salesList(section, new URLSearchParams({ q: query, page: String(page), ...(status ? { status } : {}) }).toString()).then((r) => { if (active) setRows(r); }).catch((e: unknown) => { if (active) setError(e); });
    return () => { active = false; };
  }, [isDocument, section, query, page, status, refresh]);
  useEffect(() => { void salesDraftStore.list(scope).then(setDrafts).catch(setError); }, [scope]);
  function navigate(key: string) { if (editing || new URLSearchParams(window.location.search).has("id")) setAddress(`tab=${key}`); setSection(key); setRecord(null); setEditing(false); setHistorical(false); setError(null); setNotice(""); setRows(null); setSearch(""); setQuery(""); setStatus(""); setPage(1); issuer.current.acknowledge(); }
  // The document editor is a full page with its own address (?new=… / ?edit=…), so Back and refresh behave like a page.
  useEffect(() => { const closeOnBack = () => { const params = new URLSearchParams(window.location.search); if (!params.get("new") && !params.get("edit")) setEditing(false); }; window.addEventListener("popstate", closeOnBack); return () => window.removeEventListener("popstate", closeOnBack); }, []);
  const setAddress = (query: string, push = false) => { try { window.history[push ? "pushState" : "replaceState"](push ? {salesEditor: true} : null, "", `/sales${query ? `?${query}` : ""}`); } catch { /* history unavailable */ } };
  function closeEditor() { if ((window.history.state as {salesEditor?: boolean} | null)?.salesEditor) window.history.back(); else { setEditing(false); setAddress(record ? `kind=${section}&id=${record.id}` : `tab=${section}`); } }
  function create(kind: SalesKind) { const definition = catalog.find((r) => r.key === kind); if (!definition) return; navigate(kind); setValues(newDocumentValues(definition.schema)); setEditing(true); setAddress(`new=${kind}`, true); window.scrollTo({top: 0}); }
  async function open(kind: SalesKind, id: string) { setBusy(true); setError(null); try { const item = await api.salesGet(kind, id); navigate(kind); setRecord(item); setValues(item.values); } catch (e) { setError(e); } finally { setBusy(false); } }
  function changed(next: Record<string, unknown>) {
    if (next.customer_id !== values.customer_id) next = { ...next, executive_id: null, opportunity_id: null, payment_term_id: null, delivery_address_id: null };
    if (next.delivery_method === "pickup") next = { ...next, delivery_address_id: null, delivery_charge: "0", delivery_tax_code_id: null };
    setValues(next); setNotice("");
  }
  async function save(e: FormEvent) {
    e.preventDefault(); if (!resource || !isDocument) return; setBusy(true); setError(null);
    try { const allowed = Object.keys(resource.schema.properties || {}); const body = Object.fromEntries(Object.entries(values).filter(([key]) => allowed.includes(key))); if (record) body.version = record.version;
      const command_id = issuer.current.issue(`${section}/${record?.id || "create"}`, body);
      const saved = await api.salesSave(section, { ...body, command_id }, record?.id); issuer.current.acknowledge(); setRecord(saved); setValues(saved.values); setEditing(false); setAddress(`kind=${section}&id=${saved.id}`); setRefresh((r) => r+1); setNotice("Saved with prices calculated by the shared pricing service. Review before confirming.");
    } catch (e) { setError(e); } finally { setBusy(false); }
  }
  async function queue() {
    if (!user || record || section !== "orders") return; setError(null);
    try { const body = Object.fromEntries(Object.entries(values).filter(([key]) => key in (resource?.schema.properties || {}))); const command_id = issuer.current.issue("orders/create", body); await enqueueSalesDraft(salesDraftStore, { command_id, values: body, company_id: user.company_id, user_id: user.id, created_at: new Date().toISOString(), state: "pending", error: "" }); issuer.current.acknowledge(); setDrafts(await salesDraftStore.list(scope)); setEditing(false); setAddress("tab=orders"); setNotice("Order draft saved on this device. Synchronize while connected; prices will be calculated then."); }
    catch (e) { setError(e); }
  }
  async function synchronize() {
    setBusy(true); setError(null);
    try { await synchronizeSalesDrafts(salesDraftStore, scope, (draft) => api.salesSave("orders", { ...draft.values, command_id: draft.command_id })); setRefresh((r) => r+1); setNotice("Synchronization checked. Successful drafts are now server drafts; review their current prices before confirmation."); }
    catch (e) { setError(e); } finally { setDrafts(await salesDraftStore.list(scope)); setBusy(false); }
  }
  const tabs = [["overview", "Overview"], ["quotations", "Quotations"], ["orders", "Sales orders"], ...(user?.permissions.includes("sales.credit.view") ? [["credit-positions", "Credit positions"]] : []), ["repeat-profiles", "Repeat orders"], ["reminders", "Reminders"], ["device-drafts", `Device drafts (${drafts.length})`], ...(user?.permissions.includes("pricing.view") ? [["pricing", "Price enquiry"]] : [])];
  let formSchema = resource?.schema;
  if (record && formSchema) { const properties = { ...formSchema.properties }; for (const key of ["customer_id", ...(section === "orders" ? ["source", "source_reference"] : [])]) if (properties[key]) properties[key] = { ...properties[key], readOnly: true }; formSchema = { ...formSchema, properties }; }
  if (editing && formSchema && isDocument) {
    const docName = section === "quotations" ? "quotation" : "sales order";
    const heading = record ? section === "quotations" ? `Revise ${record.code}` : `Edit ${record.code}` : `New ${docName}`;
    return <div className="sales-workspace sales-editor-page">
      <button type="button" className="sep-back" onClick={closeEditor}>← {section === "quotations" ? "Quotations" : "Sales orders"}</button>
      <div className="page-heading"><div><p className="eyebrow">QUOTATIONS & SALES ORDERS</p><h1>{heading}</h1><p className="muted">Prices, discounts, margin, tax and totals are calculated by the server. Save to review the resulting document.</p></div></div>
      <ErrorMessage error={error}/>
      <form className="panel master-form sep-form" onSubmit={(e) => void save(e)}>
        <SchemaFields schema={formSchema} value={values} onChange={changed} disabled={busy}/>
        <footer className="sep-foot"><button type="button" className="button-secondary" disabled={busy} onClick={closeEditor}>Cancel</button>
          {section === "orders" && !record && <button type="button" className="button-secondary" disabled={busy} onClick={() => void queue()}>Save order draft on device</button>}
          <button type="submit" disabled={busy}>{busy ? "Saving…" : `Save ${section === "quotations" ? "quotation" : "order draft"}`}</button></footer>
      </form>
    </div>;
  }
  return <div className="sales-workspace"><div className="page-heading"><div><p className="eyebrow">QUOTATIONS & SALES ORDERS</p><h1>{section === "overview" ? "Sales desk" : tabs.find(([key]) => key === section)?.[1]}</h1><p className="muted">One demand document across CRM, e-commerce and manual ordering.</p></div></div>
    <WorkspaceTabs label="Sales navigation" items={tabs.map(([key,label])=>({key,label}))} value={section} onChange={navigate} disabled={busy}>{!editing&&<><ErrorMessage error={error} />{notice && <p className="success-notice" role="status">{notice}</p>}</>}
    {section === "overview" && overview && <><CardCarousel className="crm-metrics" label="Sales summary">{[["Quotations", overview.quotations], ["Sales orders", overview.orders], ["Active confirmed demand", overview.confirmed_demand], ["Commercial reviews", overview.commercial_pending], ["Recorded credit holds", overview.credit_holds]].map(([label, amount]) => <article key={label} className="panel"><small>{label}</small><strong>{amount}</strong></article>)}</CardCarousel><section className="panel"><h2>Confirm once. Fulfil from the same order.</h2><p>Prepare a quotation or direct order, review its shared pricing, obtain any commercial approval, then confirm. Credit checks govern release to fulfilment.</p><p className="muted">Credit positions are verified finance balances. Fulfilment handoffs record external evidence; warehouse inventory posting follows in the Warehouse milestone.</p><button className="button-secondary" onClick={() => setRefresh((r) => r+1)}>Refresh sales desk</button></section></>}
    {section === "pricing" && <PricingCalculator scope="sales" />}
    {isDocument&&<>{record ? <SalesDocumentView key={record.id+record.version+String(historical)} kind={section} record={record} historical={historical} onChange={(item) => { const kind = "commercial_status" in item ? "orders" : "quotations"; setSection(kind); setRecord(item); setValues(item.values); setHistorical(false); setRefresh((r) => r+1); }} onRevision={(r) => { setRecord(r); setHistorical(true); }} onEdit={() => { setValues({ ...record.values, revision_note: "" }); setEditing(true); setAddress(`edit=${section}&id=${record.id}`, true); window.scrollTo({top: 0}); }} onReload={() => void open(section, record.id)} onBack={() => { setRecord(null); setRefresh((r) => r+1); }} /> : <section className="panel table-panel"><TableHeader title={section==="quotations"?"Quotations":"Sales orders"} actions={canWrite&&<button className="button-primary" disabled={busy||!resource} onClick={()=>create(section)}>{section==="quotations"?"+ New quotation":"+ New sales order"}</button>}/><form className="list-toolbar" onSubmit={(e) => { e.preventDefault(); setQuery(search); setPage(1); }}><input aria-label="Search sales documents" placeholder="Search document number or customer…" value={search} onChange={(e) => setSearch(e.target.value)} /><button className="button-secondary" type="submit">Search</button><select aria-label="Filter sales status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}><option value="">All statuses</option>{(section === "quotations" ? ["draft", "pending_approval", "approved", "rejected", "converted", "cancelled"] : ["draft", "confirmed", "credit_approved", "allocated", "picking", "packed", "dispatched", "delivered", "closed", "cancelled"]).map((s) => <option key={s} value={s}>{title(s)}</option>)}</select></form><DataTable><thead><tr><th>Document</th><th>Customer</th><th>Status</th><th>Total</th><th>Commercial / credit</th><th /></tr></thead><tbody>{rows?.items.map((row) => <tr key={row.id}><td><strong>{row.code}</strong>{row.revision && <small>Revision {row.revision}</small>}</td><td>{row.customer_name}</td><td><span className="badge">{title(row.status)}</span></td><td>{row.currency} {row.total_amount}</td><td>{row.commercial_status && title(row.commercial_status)}<small>{row.credit_status && title(row.credit_status)}</small></td><td><button className="button-text" onClick={() => void open(section, row.id)}>Open</button></td></tr>)}</tbody></DataTable>{rows?.items.length === 0 && <div className="empty-records">No sales documents yet.</div>}<div className="pagination"><button className="button-secondary" disabled={page === 1} onClick={() => setPage(page-1)}>Previous</button><span>Page {page} · {rows?.total ?? "…"} records</span><button className="button-secondary" disabled={!rows || page*25 >= rows.total} onClick={() => setPage(page+1)}>Next</button></div></section>}</>}
    {["approvals", "credit-positions", "repeat-profiles", "reminders"].includes(section) && <SalesAdministration key={section} section={section} catalog={catalog} today={overview?.today || ""} onOpen={open} />}
    {section === "device-drafts" && <section className="panel"><h2>Order drafts on this device ({drafts.length})</h2><p>Drafts belong to this account and remain on this device across signout. Synchronization creates a server draft with current prices; it never confirms an order.</p><button disabled={busy || !drafts.some((d) => d.state === "pending")} onClick={() => void synchronize()}>Synchronize order drafts</button>{drafts.map((draft) => <article className="sales-device-draft" key={draft.command_id}><strong>{draft.state === "needs_review" ? "Needs review" : "Pending synchronization"}</strong><p>{String(draft.values.customer_reference || draft.values.notes || "New order draft")} · {draft.created_at}</p>{draft.error && <p role="alert">{draft.error}</p>}<details><summary>Review captured draft</summary><KeyValues value={draft.values} limit={20}/></details><p className="muted">Pending drafts retry the same command. Check the server order list before replacing a rejected draft. Discard removes only this device copy.</p><button className="button-text" onClick={() => { void salesDraftStore.remove(scope, draft.command_id).then(() => salesDraftStore.list(scope)).then(setDrafts).catch(setError); }}>Discard this device draft</button></article>)}</section>}
  </WorkspaceTabs></div>;
}


