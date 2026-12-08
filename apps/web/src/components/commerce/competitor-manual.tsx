"use client";
/* Competitor watch › hand-entered prices: one price at a time, or a CSV file (read in the browser, saved all-or-nothing). */
import {useState} from "react";
import {Download, FileUp, X} from "lucide-react";
import {api} from "@/lib/api";
import {ReferenceInput} from "@/components/ui/reference-input";

export type SiteOption = {id: string; name: string; mode: string};
const AVAILABILITY: [string, string][] = [["unknown", "Not known"], ["in_stock", "In stock"], ["limited", "Limited"], ["backorder", "Backorder"], ["preorder", "Pre-order"], ["out_of_stock", "Out of stock"]];
const TEMPLATE = "name,brand,pack_size,price,unit,availability,url,our_code\nKagome Tomato Ketchup,Kagome,1 kg,210,per bottle,in_stock,https://competitor.example/kagome-ketchup,\n";

/** Small CSV reader: commas, quoted fields with "" escapes, CRLF or LF line ends. */
export function readCsv(text: string): Record<string, string>[] {
  const rows: string[][] = []; let row: string[] = [], cell = "", quoted = false;
  const src = text.replace(/^﻿/, "");
  for (let i = 0; i < src.length; i++) {
    const ch = src[i];
    if (quoted) { if (ch === '"' && src[i + 1] === '"') { cell += '"'; i++; } else if (ch === '"') quoted = false; else cell += ch; continue; }
    if (ch === '"') quoted = true;
    else if (ch === ",") { row.push(cell); cell = ""; }
    else if (ch === "\n" || ch === "\r") { if (ch === "\r" && src[i + 1] === "\n") i++; row.push(cell); rows.push(row); row = []; cell = ""; }
    else cell += ch;
  }
  if (cell || row.length) { row.push(cell); rows.push(row); }
  const [head, ...body] = rows.filter(r => r.some(c => c.trim()));
  if (!head) return [];
  const keys = head.map(h => h.trim().toLowerCase().replace(/\s+/g, "_"));
  return body.map(r => Object.fromEntries(keys.map((k, i) => [k, (r[i] || "").trim()])));
}

function SitePicker({sites, value, onChange}: {sites: SiteOption[]; value: string; onChange: (v: string) => void}) {
  return <label>Competitor<select required value={value} onChange={e => onChange(e.target.value)}><option value="">Choose…</option>{sites.map(s => <option key={s.id} value={s.id}>{s.name}{s.mode === "manual" ? " (manual)" : ""}</option>)}</select>
    {!sites.length && <small>Add the competitor under Sites &amp; runs first. Choose “Manual only” if it should never be visited.</small>}</label>;
}

export function ManualPriceForm({sites, initialSite, onDone, onCancel, onError}: {sites: SiteOption[]; initialSite?: string; onDone: (msg: string) => void; onCancel: () => void; onError: (e: unknown) => void}) {
  const [v, setV] = useState({site_id: initialSite || "", name: "", brand: "", pack_size: "", price: "", price_unit: "", availability: "unknown", url: "", product_id: null as string | null});
  const [busy, setBusy] = useState(false);
  async function save(e: React.FormEvent) {
    e.preventDefault(); setBusy(true);
    try {
      const r = await api.request<{created: boolean; price_changed: boolean}>("/competitor-watch/prices", "POST", {...v, price: v.price.trim() ? v.price.replace(/[₹,\s]/g, "") : null});
      onDone(r.created ? `Added ${v.name}.` : `Updated ${v.name}${r.price_changed ? " - price change recorded" : ""}.`);
    } catch (x) { onError(x); } finally { setBusy(false); }
  }
  return <form className="cw-form cw-inline-form" onSubmit={e => void save(e)}>
    <header><h2>Add a competitor price</h2><button type="button" className="button-text" onClick={onCancel} aria-label="Close"><X aria-hidden="true"/></button></header>
    <p className="muted">Entering the same product name again for the same competitor updates its price and keeps the history.</p>
    <div className="cw-grid cw-grid-3">
      <SitePicker sites={sites} value={v.site_id} onChange={site_id => setV({...v, site_id})}/>
      <label className="is-span2">Product name<input required minLength={2} maxLength={300} value={v.name} onChange={e => setV({...v, name: e.target.value})}/></label>
      <label>Brand<input maxLength={120} value={v.brand} onChange={e => setV({...v, brand: e.target.value})}/></label>
      <label>Pack size<input maxLength={120} placeholder="1 kg, pack of 50…" value={v.pack_size} onChange={e => setV({...v, pack_size: e.target.value})}/></label>
      <label>Price (₹)<input inputMode="decimal" value={v.price} onChange={e => setV({...v, price: e.target.value})}/></label>
      <label>Price is for<input maxLength={60} placeholder="per pack, per kg…" value={v.price_unit} onChange={e => setV({...v, price_unit: e.target.value})}/></label>
      <label>Availability<select value={v.availability} onChange={e => setV({...v, availability: e.target.value})}>{AVAILABILITY.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
      <label>Page address <small>(optional)</small><input type="url" maxLength={600} placeholder="https://" value={v.url} onChange={e => setV({...v, url: e.target.value})}/></label>
      <div className="is-wide"><ReferenceInput resource="products" label="Our matching product (optional)" value={v.product_id} onChange={p => setV({...v, product_id: p ? String(p) : null})}/></div>
    </div>
    <div className="form-actions"><button className="button-primary" disabled={busy || !v.site_id}>{busy ? "Saving…" : "Save price"}</button><button type="button" className="button-secondary" onClick={onCancel}>Cancel</button></div>
  </form>;
}

export function PriceImportForm({sites, initialSite, onDone, onCancel, onError}: {sites: SiteOption[]; initialSite?: string; onDone: (msg: string) => void; onCancel: () => void; onError: (e: unknown) => void}) {
  const [site, setSite] = useState(initialSite || ""); const [rows, setRows] = useState<Record<string, string>[] | null>(null); const [file, setFile] = useState(""); const [busy, setBusy] = useState(false);
  async function read(f: File | undefined) {
    if (!f) return;
    if (f.size > 2 * 1024 * 1024) { onError(new Error("Use a CSV file under 2 MB (about 1,000 rows).")); return; }
    const parsed = readCsv(await f.text());
    if (!parsed.length || !("name" in parsed[0] || "product" in parsed[0])) { onError(new Error("The file needs a header row with at least a 'name' column. Download the template to see the columns.")); return; }
    if (parsed.length > 1000) { onError(new Error(`The file has ${parsed.length} rows; import at most 1,000 at a time.`)); return; }
    setRows(parsed); setFile(f.name);
  }
  async function save() {
    if (!rows) return; setBusy(true);
    try { const r = await api.request<{created: number; updated: number; price_changes: number}>("/competitor-watch/prices/import", "POST", {site_id: site, rows}); onDone(`Imported ${file}: ${r.created} added, ${r.updated} updated, ${r.price_changes} price changes.`); }
    catch (x) { onError(x); } finally { setBusy(false); }
  }
  return <section className="cw-form cw-inline-form">
    <header><h2>Import competitor prices</h2><button type="button" className="button-text" onClick={onCancel} aria-label="Close"><X aria-hidden="true"/></button></header>
    <p className="muted">One row per product. Columns: <code>name</code> (required), <code>brand</code>, <code>pack_size</code>, <code>price</code>, <code>unit</code>, <code>availability</code>, <code>url</code>, <code>our_code</code> (your product code, to match automatically). Rows are saved all together, or not at all if any row has a problem.</p>
    <div className="cw-grid cw-grid-3">
      <SitePicker sites={sites} value={site} onChange={setSite}/>
      <label className="is-span2">CSV file<input type="file" accept=".csv,text/csv" onChange={e => void read(e.target.files?.[0])}/></label>
    </div>
    <a className="button-text cw-template" href={`data:text/csv;charset=utf-8,${encodeURIComponent(TEMPLATE)}`} download="competitor-prices-template.csv"><Download aria-hidden="true"/>Download the template</a>
    {rows && <div className="cw-preview"><strong>{rows.length} row{rows.length === 1 ? "" : "s"} ready from {file}</strong>
      <div className="table-scroll"><table className="spx-table"><thead><tr><th>Name</th><th>Pack size</th><th className="is-num">Price</th><th>Availability</th><th>Our code</th></tr></thead>
        <tbody>{rows.slice(0, 5).map((r, i) => <tr key={i}><td>{r.name || r.product}</td><td>{r.pack_size}</td><td className="is-num">{r.price}</td><td>{r.availability}</td><td>{r.our_code || r.our_sku}</td></tr>)}</tbody></table></div>
      {rows.length > 5 && <small className="muted">…and {rows.length - 5} more</small>}</div>}
    <div className="form-actions"><button type="button" className="button-primary" disabled={busy || !rows || !site} onClick={() => void save()}><FileUp aria-hidden="true"/>{busy ? "Importing…" : "Import prices"}</button><button type="button" className="button-secondary" onClick={onCancel}>Cancel</button></div>
  </section>;
}
