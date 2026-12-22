"use client";
/* Storefront › Products: merchandising view over the Product Master with storefront readiness per item. */
import {useEffect, useRef, useState} from "react";
import Link from "next/link";
import {AlertTriangle, Boxes, CheckCircle2, ChevronDown, CircleSlash, ExternalLink, ImageOff, Layers, LayoutList, Package, PackagePlus, Plus, Search, Wrench} from "lucide-react";
import {api} from "@/lib/api";
import {formatMoney, formatNumber} from "@/lib/format";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {CatalogImport} from "./catalog-import";
import "./store-products.css";

export type CatalogRow = {kind: "simple" | "virtual" | "configurable" | "grouped" | "bundle"; id: string; code: string; name: string; image_id: string | null; image_product_id: string | null; category: string;
  price_from: string | null; price_to: string | null; variant_count: number | null; stock: number; visibility: string; url_key: string; is_active: boolean; live: boolean;
  issues: {code: string; label: string; blocking: boolean}[]; updated_at: string};
type Page = {items: CatalogRow[]; total: number; page: number; page_size: number};

const KINDS: Record<CatalogRow["kind"], [string, typeof Package]> = {simple: ["Simple", Package], configurable: ["Configurable", Layers], grouped: ["Grouped", LayoutList], bundle: ["Bundle", PackagePlus], virtual: ["Virtual / service", Wrench]};
const VIS: Record<string, string> = {catalog_search: "Catalog, Search", catalog: "Catalog", search: "Search", none: "Not visible individually"};
export const editHref = (r: {kind: string; id: string}, from = "") => (r.kind === "configurable" ? `/commerce/products/configurable/${r.id}` : r.kind === "grouped" || r.kind === "bundle" ? `/commerce/products/set/${r.id}` : `/commerce/products/${r.id}`) + (from ? `?from=${from}` : "");

export function AddProductMenu({from = ""}: {from?: string}) {
  const q = from ? `&from=${from}` : "";
  const [open, setOpen] = useState(false); const ref = useRef<HTMLDivElement>(null);
  useEffect(() => { const close = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); }; document.addEventListener("click", close); return () => document.removeEventListener("click", close); }, []);
  return <div className="spx-add" ref={ref}>
    <Link className="button-primary" href={`/commerce/products/new?type=simple${q}`}><Plus aria-hidden="true"/>Add product</Link>
    <button type="button" className="button-primary spx-add-more" aria-label="Choose product type" aria-expanded={open} onClick={() => setOpen(!open)}><ChevronDown aria-hidden="true"/></button>
    {open && <div className="spx-menu" role="menu">
      <Link role="menuitem" href={`/commerce/products/new?type=simple${q}`}><Package aria-hidden="true"/><span><strong>Simple product</strong><small>One physical item with its own SKU</small></span></Link>
      <Link role="menuitem" href={`/commerce/products/new?type=configurable${q}`}><Layers aria-hidden="true"/><span><strong>Configurable product</strong><small>Options such as size or colour, a SKU per variant</small></span></Link>
      <Link role="menuitem" href={`/commerce/products/new?type=grouped${q}`}><LayoutList aria-hidden="true"/><span><strong>Grouped product</strong><small>A set of standalone products on one page</small></span></Link>
      <Link role="menuitem" href={`/commerce/products/new?type=bundle${q}`}><PackagePlus aria-hidden="true"/><span><strong>Bundle product</strong><small>Build-your-own kit from option groups</small></span></Link>
      <Link role="menuitem" href={`/commerce/products/new?type=virtual${q}`}><Wrench aria-hidden="true"/><span><strong>Virtual product / service</strong><small>No shipping or stock (storefront sale coming)</small></span></Link>
    </div>}
  </div>;
}

export function StoreProducts({standalone = false, storeSlug, context = "store"}: {standalone?: boolean; storeSlug?: string; context?: "store" | "masters"}) {
  const from = context === "masters" ? "masters" : "";
  const [data, setData] = useState<Page | null>(null);
  const [q, setQ] = useState(""); const [query, setQuery] = useState("");
  const [state, setState] = useState("all"); const [kind, setKind] = useState("all"); const [page, setPage] = useState(1);
  const [error, setError] = useState<unknown>(null);
  const [slug, setSlug] = useState(storeSlug || "");
  useEffect(() => { if (!storeSlug) void api.request<{slug: string}>("/commerce/admin/settings").then(r => setSlug(r.slug)).catch(() => undefined); }, [storeSlug]);
  useEffect(() => { let active = true; void api.request<Page>(`/commerce/admin/catalog/products?${new URLSearchParams({q: query, state, kind, page: String(page)})}`).then(r => { if (active) setData(r); }).catch(e => { if (active) setError(e); }); return () => { active = false; }; }, [query, state, kind, page]);

  const body = <section className="spx">
    <div className="spx-bar">
      <form className="spx-search" role="search" onSubmit={e => { e.preventDefault(); setQuery(q); setPage(1); }}><Search aria-hidden="true"/><input aria-label="Search products" placeholder="Search name, SKU or family…" value={q} onChange={e => setQ(e.target.value)}/></form>
      <div className="spx-chips" role="group" aria-label="Storefront status">{[["all", "All"], ["live", "Live in store"], ["not_live", "Not live"], ["approved_not_live", "Approved, not live"], ["attention", "Needs attention"]].map(([k, l]) => <button key={k} type="button" aria-pressed={state === k} onClick={() => { setState(k); setPage(1); }}>{l}</button>)}</div>
      <select aria-label="Product type" value={kind} onChange={e => { setKind(e.target.value); setPage(1); }}><option value="all">All types</option><option value="simple">Simple</option><option value="configurable">Configurable</option><option value="grouped">Grouped</option><option value="bundle">Bundle</option><option value="virtual">Virtual / service</option></select>
      {!standalone && <AddProductMenu from={from}/>}
    </div>
    <ErrorMessage error={error}/>
    <div className="table-scroll"><table className="spx-table">
      <thead><tr><th>Product</th><th>Type</th><th>Category</th><th className="is-num">Price</th><th className="is-num">Available</th><th>Visibility</th><th>Storefront</th><th aria-label="Actions"/></tr></thead>
      <tbody>{data?.items.map(r => { const [label, Icon] = KINDS[r.kind]; const blocking = r.issues.filter(i => i.blocking); return <tr key={r.id} className={r.is_active ? "" : "is-inactive"}>
        <td><Link className="spx-product" href={editHref(r, from)}><span className="spx-thumb">{r.image_id && r.image_product_id ? <img src={`/api/masters/products/${r.image_product_id}/files/${r.image_id}`} alt="" loading="lazy"/> : <ImageOff aria-hidden="true"/>}</span><span><strong>{r.name}</strong><small>{r.code}{r.variant_count ? ` · ${r.variant_count} variants` : ""}</small></span></Link></td>
        <td><span className={`spx-kind kind-${r.kind}`}><Icon aria-hidden="true"/>{label}</span></td>
        <td>{r.category || <span className="muted">—</span>}</td>
        <td className="is-num">{r.price_from == null ? "—" : r.price_from === r.price_to ? formatMoney(r.price_from) : `${formatMoney(r.price_from)} – ${formatMoney(r.price_to)}`}</td>
        <td className="is-num">{r.kind === "virtual" ? "—" : formatNumber(r.stock)}</td>
        <td><span className="spx-vis">{VIS[r.visibility] || r.visibility}</span></td>
        <td>{!r.is_active ? <span className="spx-state is-off"><CircleSlash aria-hidden="true"/>Inactive</span> : r.live ? <span className="spx-state is-live"><CheckCircle2 aria-hidden="true"/>Live</span>
          : <span className="spx-state is-warn" title={blocking.map(i => i.label).join("\n")}><AlertTriangle aria-hidden="true"/>{blocking[0]?.label || "Not live"}</span>}
          {r.issues.filter(i => !i.blocking).length > 0 && <small className="spx-advice">{r.issues.filter(i => !i.blocking).map(i => i.label).join(" · ")}</small>}</td>
        <td className="spx-actions"><Link className="button-secondary" href={editHref(r, from)}>Edit</Link>{r.live && slug && <a className="button-text" href={`/shop/${slug}/p/${r.url_key}`} target="_blank" rel="noopener noreferrer" aria-label={`View ${r.name} in store`}><ExternalLink aria-hidden="true"/></a>}</td>
      </tr>; })}</tbody>
    </table></div>
    {data?.items.length === 0 && <p className="spx-empty"><Boxes aria-hidden="true"/>No products match. Try another search or filter.</p>}
    {data && data.total > data.page_size && <div className="pagination"><button disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page} of {Math.ceil(data.total / data.page_size)} · {data.total} items</span><button disabled={page * data.page_size >= data.total} onClick={() => setPage(page + 1)}>Next</button></div>}
  </section>;

  if (!standalone) return body;
  const masters = context === "masters";
  return <div className="spx-page">{masters && <Link className="spx-back" href="/masters">← Master Data</Link>}<div className="page-heading"><div><p className="eyebrow">{masters ? "MASTER DATA" : "CUSTOMER E-COMMERCE"}</p><h1>Products</h1><p className="muted">{masters ? `${data?.total ?? "…"} shared records. One Product Master record per item, used by Sales, Purchasing, the warehouse and the storefront.` : "Every product is one Product Master record shared with Sales, Purchasing and the warehouse. This view shows how each appears in the storefront."}</p></div>
    <div className="spx-head-actions">{masters ? <Link className="button-secondary" href="/commerce/products">Storefront view</Link> : <><CatalogImport/><Link className="button-secondary" href="/commerce/products/approvals">Approvals</Link><Link className="button-secondary" href="/commerce/products/reviews">Reviews</Link><Link className="button-secondary" href="/commerce">Storefront administration</Link></>}<AddProductMenu from={from}/></div></div>{body}</div>;
}
