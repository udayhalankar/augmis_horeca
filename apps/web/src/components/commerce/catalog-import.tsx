"use client";
/* Import products from a CSV. Rows that share a family code become one configurable product with options; everything arrives as a draft for approval. */
import {useRef, useState} from "react";
import Link from "next/link";
import {Download, Upload, X} from "lucide-react";
import {api} from "@/lib/api";
import {ErrorMessage} from "@/components/masters/master-workspace";

type Result = {rows: number; created: {simple: number; configurable: number; variants: number}; skipped: {listing: string; message: string}[]; errors: {listing: string; message: string}[]};

export function CatalogImport() {
  const [open, setOpen] = useState(false); const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Result | null>(null); const [error, setError] = useState<unknown>(null);
  const file = useRef<HTMLInputElement>(null);

  async function upload(f: File) {
    setBusy(true); setError(null); setResult(null);
    try { const data = new FormData(); data.append("file", f); setResult(await api.request<Result>("/commerce/admin/catalog/import", "POST", data)); }
    catch (e) { setError(e); } finally { setBusy(false); if (file.current) file.current.value = ""; }
  }

  return <>
    <button type="button" className="button-secondary" onClick={() => setOpen(!open)}><Upload aria-hidden="true"/>Import CSV</button>
    {open && <section className="panel ci-panel" aria-label="Import products">
      <div className="ci-head"><h2>Import products</h2><button type="button" className="button-text" aria-label="Close import" onClick={() => setOpen(false)}><X aria-hidden="true"/></button></div>
      <p className="muted">One row per sellable SKU. Rows with the same <code>family_code</code> become one product with options (for example Size or Pack size), so customers pick the option on a single listing. Products arrive as drafts and wait on the <Link href="/commerce/products/approvals">Product approvals</Link> page.</p>
      <div className="ci-actions">
        <a className="button-secondary" href="/api/commerce/admin/catalog/import/template.csv"><Download aria-hidden="true"/>Download template</a>
        <label className="button-primary ci-file"><Upload aria-hidden="true"/>{busy ? "Importing…" : "Choose CSV file"}
          <input ref={file} type="file" accept=".csv,text/csv" aria-label="Product CSV file" disabled={busy} onChange={e => { const f = e.target.files?.[0]; if (f) void upload(f); }}/></label>
      </div>
      <ErrorMessage error={error}/>
      {result && <div className="ci-result" role="status">
        <p><strong>{result.rows}</strong> rows read · <strong>{result.created.configurable}</strong> products with options ({result.created.variants} variants) · <strong>{result.created.simple}</strong> simple products · {result.skipped.length} skipped · {result.errors.length} errors</p>
        {result.created.configurable + result.created.simple > 0 && <p><Link href="/commerce/products/approvals">Review and approve the new products →</Link></p>}
        {result.skipped.length > 0 && <details><summary>Skipped ({result.skipped.length})</summary><ul>{result.skipped.slice(0, 100).map((s, i) => <li key={i}><strong>{s.listing}</strong> — {s.message}</li>)}</ul></details>}
        {result.errors.length > 0 && <details open><summary>Errors ({result.errors.length})</summary><ul>{result.errors.slice(0, 100).map((s, i) => <li key={i}><strong>{s.listing}</strong> — {s.message}</li>)}</ul></details>}
      </div>}
    </section>}
  </>;
}
