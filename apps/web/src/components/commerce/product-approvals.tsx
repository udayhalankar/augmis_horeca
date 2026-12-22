"use client";
/* Product approvals: new and imported products wait here as drafts until an approver lists them on the catalogue and storefront. */
import {Fragment, useEffect, useState} from "react";
import Link from "next/link";
import {AlertTriangle, ArrowDown, ArrowUp, ArrowUpDown, Boxes, Check, ChevronDown, ChevronRight, ImageOff, Layers, Package, Search, X} from "lucide-react";
import {api} from "@/lib/api";
import {useSession} from "@/components/session-provider";
import {formatMoney} from "@/lib/format";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {editHref} from "./store-products";
import "./store-products.css";
import "./product-approvals.css";

type Listing = {kind: "simple" | "configurable"; id: string; code: string; name: string; brand: string; category: string; subcategory: string; hsn_sac: string; gst_rate: string;
  uom: string; description: string; preferred_supplier: string; options: {name: string; values: string[]}[];
  variants: {id: string; code: string; label: string; price: string; cost: string}[]; price_from: string; price_to: string;
  image_id: string | null; image_product_id: string | null; warnings: string[]; updated_at: string};
type Page = {items: Listing[]; total: number; page: number; page_size: number; counts: {draft: number; blocked: number}};
const key = (r: {kind: string; id: string}) => `${r.kind}:${r.id}`;
type SortKey = "updated_at" | "name" | "brand" | "category" | "hsn" | "unit" | "price" | "supplier" | "checks";
const COLUMNS: {key: SortKey; label: string; num?: boolean}[] = [{key: "name", label: "Product"}, {key: "brand", label: "Brand"}, {key: "category", label: "Category"},
  {key: "hsn", label: "HSN · GST"}, {key: "unit", label: "Unit"}, {key: "price", label: "Price", num: true}, {key: "supplier", label: "Preferred supplier"}, {key: "checks", label: "Checks"}];

export function ProductApprovals() {
  const {user} = useSession();
  const canApprove = !!user?.permissions.includes("masters.products.approve");
  const [status, setStatus] = useState<"draft" | "blocked">("draft");
  const [q, setQ] = useState(""); const [query, setQuery] = useState(""); const [page, setPage] = useState(1);
  const [data, setData] = useState<Page | null>(null); const [error, setError] = useState<unknown>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set()); const [open, setOpen] = useState<Set<string>>(new Set());
  const [publish, setPublish] = useState(true); const [rejecting, setRejecting] = useState(false); const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false); const [notice, setNotice] = useState(""); const [refresh, setRefresh] = useState(0);
  const [sort, setSort] = useState<{key: SortKey; direction: "asc" | "desc"}>({key: "updated_at", direction: "desc"});

  useEffect(() => {
    let active = true;
    void api.request<Page>(`/commerce/admin/catalog/approvals?${new URLSearchParams({status, q: query, page: String(page), sort: sort.key, direction: sort.direction})}`)
      .then(r => { if (active) { setData(r); setError(null); } }).catch(e => { if (active) setError(e); });
    return () => { active = false; };
  }, [status, query, page, sort, refresh]);
  const sortBy = (k: SortKey) => { setSort(s => s.key === k ? {key: k, direction: s.direction === "asc" ? "desc" : "asc"} : {key: k, direction: k === "price" ? "desc" : "asc"}); setPage(1); };

  const rows = data?.items || [];
  const chosen = rows.filter(r => picked.has(key(r)));
  const allPicked = rows.length > 0 && chosen.length === rows.length;
  const toggle = (set: Set<string>, k: string) => { const next = new Set(set); if (next.has(k)) next.delete(k); else next.add(k); return next; };

  async function decide(action: "approve" | "reject") {
    if (!chosen.length) return;
    setBusy(true); setError(null);
    try {
      const r = await api.request<{listings: unknown[]}>("/commerce/admin/catalog/approvals", "POST", {action, items: chosen.map(c => ({kind: c.kind, id: c.id})), reason, publish});
      const n = r.listings.length;
      setNotice(action === "approve" ? `${n} listing${n === 1 ? "" : "s"} approved${publish ? " and published where ready" : ""}.` : `${n} listing${n === 1 ? "" : "s"} rejected.`);
      setPicked(new Set()); setRejecting(false); setReason(""); setRefresh(x => x + 1);
    } catch (e) { setError(e); } finally { setBusy(false); }
  }

  const tab = (s: "draft" | "blocked", label: string) => <button type="button" role="tab" aria-selected={status === s} onClick={() => { setStatus(s); setPage(1); setPicked(new Set()); setNotice(""); }}>
    {label}<span className="pa-count">{data?.counts[s] ?? "…"}</span></button>;

  return <div className="spx-page pa-page">
    <div className="page-heading"><div><p className="eyebrow">PRODUCT CATALOGUE</p><h1>Product approvals</h1>
      <p className="muted">New and imported products stay as drafts. They can&apos;t be sold or published until they are approved here.</p></div>
      <div className="spx-head-actions"><Link className="button-secondary" href="/commerce/products">Store products</Link></div></div>

    <div className="pa-tabs" role="tablist" aria-label="Approval status">{tab("draft", "Awaiting approval")}{tab("blocked", "Rejected")}</div>

    <section className="spx">
      <div className="spx-bar">
        <form className="spx-search" role="search" onSubmit={e => { e.preventDefault(); setQuery(q); setPage(1); }}><Search aria-hidden="true"/>
          <input aria-label="Search products awaiting approval" placeholder="Search name, SKU or brand…" value={q} onChange={e => setQ(e.target.value)}/></form>
        {canApprove && <div className="pa-actions">
          <span className="muted">{chosen.length} selected</span>
          <label className="pa-check"><input type="checkbox" checked={publish} onChange={e => setPublish(e.target.checked)}/>Publish to storefront</label>
          <button type="button" className="button-primary" disabled={busy || !chosen.length} onClick={() => void decide("approve")}><Check aria-hidden="true"/>{status === "blocked" ? "Approve again" : "Approve"}</button>
          {status === "draft" && <button type="button" className="button-secondary" disabled={busy || !chosen.length} onClick={() => setRejecting(true)}><X aria-hidden="true"/>Reject</button>}
        </div>}
      </div>
      {!canApprove && <p className="pa-note">You can review this list, but only a product approver can approve or reject.</p>}
      {rejecting && <form className="pa-reject" onSubmit={e => { e.preventDefault(); void decide("reject"); }}>
        <label>Reason for rejecting {chosen.length} listing{chosen.length === 1 ? "" : "s"}<input aria-label="Reason for rejecting" required maxLength={500} value={reason} onChange={e => setReason(e.target.value)} placeholder="For example: wrong HSN code, duplicate of an existing product"/></label>
        <button className="button-primary" disabled={busy || !reason.trim()}>Reject</button><button type="button" className="button-text" onClick={() => setRejecting(false)}>Cancel</button></form>}
      {notice && <p className="pa-notice" role="status">{notice}</p>}
      <ErrorMessage error={error}/>

      <div className="table-scroll"><table className="spx-table pa-table">
        <thead><tr>
          {canApprove && <th className="pa-pick"><input type="checkbox" aria-label="Select all on this page" checked={allPicked} onChange={() => setPicked(allPicked ? new Set() : new Set(rows.map(key)))}/></th>}
          {COLUMNS.map(c => <th key={c.key} className={c.num ? "is-num" : undefined} aria-sort={sort.key === c.key ? (sort.direction === "asc" ? "ascending" : "descending") : undefined}>
            <button type="button" className="pa-sort" onClick={() => sortBy(c.key)} title={`Sort by ${c.label.toLowerCase()}`}>{c.label}
              {sort.key === c.key ? (sort.direction === "asc" ? <ArrowUp aria-hidden="true"/> : <ArrowDown aria-hidden="true"/>) : <ArrowUpDown aria-hidden="true" className="pa-sort-idle"/>}</button></th>)}</tr></thead>
        <tbody>{rows.map(r => { const k = key(r); const expanded = open.has(k); return <Fragment key={k}>
          <tr className={picked.has(k) ? "is-picked" : ""}>
            {canApprove && <td className="pa-pick"><input type="checkbox" aria-label={`Select ${r.name}`} checked={picked.has(k)} onChange={() => setPicked(toggle(picked, k))}/></td>}
            <td><div className="pa-product">
              {r.kind === "configurable" ? <button type="button" className="pa-expand" aria-expanded={expanded} aria-label={`${expanded ? "Hide" : "Show"} variants of ${r.name}`} onClick={() => setOpen(toggle(open, k))}>{expanded ? <ChevronDown aria-hidden="true"/> : <ChevronRight aria-hidden="true"/>}</button> : <span className="pa-expand-gap"/>}
              <Link className="spx-product" href={editHref(r)}><span className="spx-thumb">{r.image_id && r.image_product_id ? <img src={`/api/masters/products/${r.image_product_id}/files/${r.image_id}`} alt="" loading="lazy"/> : <ImageOff aria-hidden="true"/>}</span>
                <span><strong>{r.name}</strong><small>{r.kind === "configurable" ? <><Layers aria-hidden="true" className="pa-kind"/>{r.variants.length} variants · {r.options.map(o => `${o.name}: ${o.values.join(", ")}`).join(" · ")}</> : <><Package aria-hidden="true" className="pa-kind"/>{r.code}</>}</small></span></Link>
            </div></td>
            <td>{r.brand || <span className="muted">—</span>}</td>
            <td>{r.category || <span className="muted">—</span>}{r.subcategory && <small className="pa-sub">{r.subcategory}</small>}</td>
            <td>{r.hsn_sac || <span className="muted">—</span>} · {Number(r.gst_rate)}%</td>
            <td>{r.uom}</td>
            <td className="is-num">{r.price_from === r.price_to ? formatMoney(r.price_from) : `${formatMoney(r.price_from)} – ${formatMoney(r.price_to)}`}</td>
            <td>{r.preferred_supplier || <span className="muted">—</span>}</td>
            <td>{r.warnings.length ? <span className="pa-warn" title={r.warnings.join("\n")}><AlertTriangle aria-hidden="true"/>{r.warnings.join(" · ")}</span> : <span className="pa-ok"><Check aria-hidden="true"/>Ready</span>}</td>
          </tr>
          {expanded && r.variants.map(v => <tr key={v.id} className="pa-variant">
            {canApprove && <td/>}<td><span className="pa-variant-label">{v.label}</span><small>{v.code}</small></td><td/><td/><td/><td/>
            <td className="is-num">{formatMoney(v.price)}</td><td colSpan={2}><small className="muted">Cost {formatMoney(v.cost)}</small></td></tr>)}
        </Fragment>; })}</tbody>
      </table></div>
      {data && rows.length === 0 && <p className="spx-empty"><Boxes aria-hidden="true"/>{status === "draft" ? "Nothing is waiting for approval." : "No rejected products."}</p>}
      {data && data.total > data.page_size && <div className="pagination"><button disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page} of {Math.ceil(data.total / data.page_size)} · {data.total} listings</span><button disabled={page * data.page_size >= data.total} onClick={() => setPage(page + 1)}>Next</button></div>}
    </section>
  </div>;
}
