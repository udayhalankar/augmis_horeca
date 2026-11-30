"use client";

import {FormDialogFrame,DialogForm} from "../ui/form-dialog";
import {TableHeader} from '@/components/ui/table-header';
import {DataTable} from '@/components/ui/data-table';
import Link from "next/link";
import {ArrowRight, BadgePercent, Gauge, IndianRupee, Layers, Megaphone, ShieldCheck, Tags, UserRoundCheck, type LucideIcon} from "lucide-react";
import "./pricing-cards.css";
import { useEffect, useState } from "react";
import type { Page, PricingRecord, ResourceDefinition } from "@nexahoreca/api-client";
import { api } from "@/lib/api";
import { ErrorMessage } from "@/components/masters/master-workspace";
import { defaults, SchemaFields, title } from "@/components/masters/schema-form";
import { PricingCalculator } from "./pricing-calculator";

const CARD_ICONS: Record<string, LucideIcon> = {"price-lists": IndianRupee, "price-items": Tags, "customer-prices": UserRoundCheck, "category-discounts": BadgePercent, "quantity-slabs": Layers, promotions: Megaphone, policy: ShieldCheck, rules: Gauge};
const descriptions: Record<string, string> = {
  "price-items": "Set prices per product and UOM in your standard, wholesale, key-account and e-commerce price lists.",
  "customer-prices": "Maintain dated customer/product agreements that take precedence over list prices.",
  "category-discounts": "Apply customer-specific discounts to the closest matching product category.",
  "quantity-slabs": "Configure quantity ranges in product UOMs, with optional customer and price-list targeting.",
  promotions: "Run dated product or category promotions, optionally for a specific customer. One promotion wins by priority and discount.",
  policy: "Configure margin floors, salesperson limits, approval thresholds, quote validity and basket thresholds.",
};

export function PricingWorkspace({ section }: { section?: string }) {
  const [catalog, setCatalog] = useState<ResourceDefinition[] | null>(null);
  const [result, setResult] = useState<Page<PricingRecord> | null>(null);
  const [record, setRecord] = useState<PricingRecord | null>(null);
  const [editing, setEditing] = useState(false);
  const [values, setValues] = useState<Record<string, unknown>>({});
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [active, setActive] = useState("");
  const [page, setPage] = useState(1);
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState("");
  const definition = catalog?.find((r) => r.key === section);
  useEffect(() => { let live = true; void api.pricingCatalog().then((data) => { if (live) setCatalog(data); }).catch((e: unknown) => { if (live) setError(e); }); return () => { live = false; }; }, []);
  useEffect(() => {
    if (!definition || !section) return;
    let live = true;
    async function load() {
      if (section === "policy") { const data = await api.pricingPolicy(); if (live) { setValues(data); setEditing(true); } }
      else { const params = new URLSearchParams({ q: query, page: String(page) }); if (active) params.set("active", active); const data = await api.pricingList(section!, params.toString()); if (live) setResult(data); }
    }
    void load().catch((e: unknown) => { if (live) setError(e); });
    return () => { live = false; };
  }, [section, definition, page, query, active, revision]);
  async function open(id: string) {
    if (!section) return;
    setBusy(true); setError(null); setNotice("");
    try { const current = await api.pricingGet(section, id); setRecord(current); setValues(current.values); setEditing(true); }
    catch (e) { setError(e); } finally { setBusy(false); }
  }
  async function save(e: React.FormEvent) {
    e.preventDefault(); if (!section) return; setBusy(true); setError(null); setNotice("");
    try {
      if (section === "policy") setValues(await api.savePricingPolicy(values));
      else { const saved = await api.pricingSave(section, values, record?.id); setRecord(saved); setValues(saved.values); }
      setNotice("Pricing configuration saved."); setRevision((n) => n + 1);
    } catch (e) { setError(e); } finally { setBusy(false); }
  }
  if (!catalog) return <><p>Loading pricing…</p><ErrorMessage error={error} /></>;
  if (section === "calculator") return <><div className="page-heading"><div><Link className="back-link" href="/pricing">← Pricing & commercial</Link><h1>Price enquiry</h1><p className="muted">The same calculation service used by CRM, e-commerce and sales orders.</p></div></div><PricingCalculator /></>;
  if (!section) return <><div className="page-heading"><div><p className="eyebrow">PRICING & COMMERCIAL</p><h1>Consistent prices. Clear decisions.</h1><p className="muted">Manage your commercial configuration and see exactly how a customer’s price is calculated.</p></div><Link href="/pricing/calculator" className="button-primary">Open price calculator →</Link></div><ErrorMessage error={error} /><div className="pricing-intro panel"><strong>One engine across every channel</strong><p>Customer agreements, price lists, quantity slabs and promotions feed the same pricing service. Margin and discount exceptions are flagged for approval.</p></div><div className="pricing-cards">{[{key: "price-lists", href: "/masters/price-lists", title: "Price lists", text: "Standard HORECA, wholesale, key account and e-commerce price lists.", manage: true},
  ...catalog.map((r) => ({key: r.key, href: `/pricing/${r.key}`, title: r.title, text: descriptions[r.key] || "", manage: r.can_manage}))].map((c) => { const Icon = CARD_ICONS[c.key] || Tags; return <Link href={c.href} key={c.key} className="pricing-card">
    <span className={`pricing-card-icon tone-${c.key}`}><Icon aria-hidden="true"/></span><h2>{c.title}</h2><p>{c.text}</p>
    <span className="pricing-card-action">{c.manage ? "View & manage" : "View configuration"}<ArrowRight aria-hidden="true"/></span></Link>; })}</div></>;
  if (!definition) return <section className="panel"><h1>Pricing area unavailable</h1><Link href="/pricing">Back to pricing</Link></section>;
  const canManage = definition.can_manage;
  return <><div className="page-heading"><div><Link href="/pricing" className="back-link">← Pricing & commercial</Link><h1>{definition.title}</h1><p className="muted">{descriptions[section]}</p></div></div>
    {(!editing||section==="policy")&&<><ErrorMessage error={error} />{notice && <p className="success-notice" role="status">{notice}</p>}</>}
    {editing&&<FormDialogFrame inline={section==="policy"} title={record?"Pricing rule details":"New pricing rule"} onClose={()=>{setEditing(false);setError(null);}} busy={busy} feedback={<><ErrorMessage error={error}/>{notice&&<p className="success-notice" role="status">{notice}</p>}</>}><DialogForm className="panel master-form" onSubmit={(e) => void save(e)} footer={<><div className="form-actions">{canManage && <button type="submit" disabled={busy}>{busy ? "Saving…" : "Save pricing rule"}</button>}{record && <button className="button-secondary" type="button" disabled={busy} onClick={() => void open(record.id)}>Reload rule</button>}{section !== "policy" && <button className="button-text" type="button" onClick={() => { setEditing(false); setError(null); }}>Close</button>}</div></>}><div className="editor-heading"><h2>{section === "policy" ? "Company commercial rules" : record ? "Edit pricing rule" : "New pricing rule"}</h2>{section !== "policy" && <button className="button-secondary" type="button" onClick={() => { setEditing(false); setError(null); setNotice(""); }}>Back to list</button>}</div><SchemaFields schema={definition.schema} value={values} onChange={setValues} disabled={!canManage || busy} /></DialogForm></FormDialogFrame>}{section!=="policy"&&<section className="panel table-panel"><TableHeader title={`${definition.title} records`} actions={canManage && section !== "policy" && <button className="button-primary" onClick={() => { setRecord(null); setValues(defaults(definition.schema) as Record<string, unknown>); setEditing(true); setError(null); setNotice(""); }}>+ Add rule</button>}/>
      <form className="list-toolbar" onSubmit={(e) => { e.preventDefault(); setQuery(search); setPage(1); }}><input aria-label="Search pricing rules" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search product, customer, price list or promotion…" /><button className="button-secondary" type="submit">Search</button><select aria-label="Filter pricing status" value={active} onChange={(e) => { setActive(e.target.value); setPage(1); }}><option value="">All rules</option><option value="true">Active</option><option value="false">Inactive</option></select></form>
      <DataTable><thead><tr><th>Applies to</th><th>Price / discount</th><th>Effective dates</th><th>Status</th><th /></tr></thead><tbody>{result?.items.map((item) => <tr key={item.id}><td>{item.values.name ? <strong>{String(item.values.name)}</strong> : null}{Object.entries(item.labels).filter(([key]) => key !== "uom_id").map(([key, value]) => <small key={key}><strong>{title(key)}:</strong> {value}</small>)}{item.labels.uom_id && <small>Per {item.labels.uom_id}</small>}{item.values.min_quantity !== undefined && <small>Qty {String(item.values.min_quantity)} – {item.values.max_quantity == null ? "unlimited" : String(item.values.max_quantity)}</small>}</td><td>{item.values.unit_price != null ? <strong>{String(item.values.unit_price)}</strong> : <strong>{String(item.values.discount_percent)}%</strong>}{item.values.priority !== undefined && <small>Priority {String(item.values.priority)}</small>}</td><td>{String(item.values.effective_from || "Any start")}<small>to {String(item.values.effective_to || "No end date")}</small></td><td><span className={`badge ${item.values.is_active ? "success" : "warning"}`}>{item.values.is_active ? "Active" : "Inactive"}</span></td><td><button className="button-text" disabled={busy} onClick={() => void open(item.id)}>{canManage ? "Edit" : "View"}</button></td></tr>)}</tbody></DataTable>
      {result?.items.length === 0 && <div className="empty-records"><h2>No pricing rules yet</h2><p>Create a rule or adjust the search. Changes use the shared company masters.</p></div>}
      <div className="pagination"><button className="button-secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page} • {result?.total ?? 0} rules</span><button className="button-secondary" disabled={!result || page * result.page_size >= result.total} onClick={() => setPage(page + 1)}>Next</button></div>
    </section>}
  </>;
}
