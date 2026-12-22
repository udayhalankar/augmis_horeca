"use client";
/* Market data: upload India Post offices (pincodes) and restaurant/hotel lists for sales planning and territories.
   Restaurant files can be tens of megabytes, so the page reads them here and sends them in batches with progress;
   the post office workbook is sent whole and read on the server. */
import { useCallback, useEffect, useRef, useState, type ChangeEvent } from "react";
import { FileSpreadsheet, MapPinned, Store, Upload } from "lucide-react";
import { hasPermission } from "@nexahoreca/shared";
import { api } from "@/lib/api";
import { useSession } from "@/components/session-provider";
import { DataTable } from "@/components/ui/data-table";
import "./market-data.css";

type Summary = {
  post_offices: { offices: number; pincodes: number; states: number; updated_at: string | null };
  pincode_areas: { pincodes: number; population: number; year: number | null; updated_at: string | null };
  outlets: { city: string; count: number; with_pincode: number; updated_at: string | null; from_address: number; from_nearby: number }[];
  outlet_total: number;
};
type FileJob = { name: string; size: number; done: number; total: number; saved: number; skipped: number; state: "waiting" | "reading" | "saving" | "done" | "failed"; error?: string };

const BATCH = 500;
const COLUMNS = ["id", "name"];
const n = (v: number | null | undefined) => (v ?? 0).toLocaleString("en-IN");
const when = (v: string | null) => v ? new Date(v).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "—";

/** CSV rows from text, honouring quotes and line breaks inside quoted fields. */
function* csvRows(text: string): Generator<string[]> {
  let row: string[] = [], field = "", quoted = false, i = text.charCodeAt(0) === 0xfeff ? 1 : 0;
  for (; i < text.length; i++) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"') { if (text[i + 1] === '"') { field += '"'; i++; } else quoted = false; }
      else field += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === ",") { row.push(field); field = ""; }
    else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && text[i + 1] === "\n") i++;
      row.push(field); field = "";
      if (row.length > 1 || row[0] !== "") yield row;
      row = [];
    } else field += ch;
  }
  if (field !== "" || row.length) { row.push(field); yield row; }
}

/** Business Intelligence: administrators only (owner and system administrator). */
export function MarketData() {
  const { user } = useSession();
  if (!user) return null;
  if (!hasPermission(user.permissions, "bi.access")) return <div className="mkd-page"><div className="page-heading"><div><p className="eyebrow">PLANNING &amp; ANALYTICS</p><h1>Market data</h1>
    <p className="muted">Only administrators can open this page (Business Intelligence).</p></div></div></div>;
  return <MarketDataPage canLoadPincodes={hasPermission(user.permissions, "platform.owner.manage")} />;
}

function MarketDataPage({ canLoadPincodes }: { canLoadPincodes: boolean }) {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [error, setError] = useState("");
  const [jobs, setJobs] = useState<FileJob[]>([]);
  const [offices, setOffices] = useState<{ busy: boolean; message: string; failed?: boolean }>({ busy: false, message: "" });
  const [filling, setFilling] = useState<{ busy: boolean; message: string; failed?: boolean }>({ busy: false, message: "" });
  const busy = jobs.some((j) => j.state === "reading" || j.state === "saving" || j.state === "waiting");
  const stop = useRef(false);

  const load = useCallback(async () => {
    try { setSummary(await api.request<Summary>("/market-data/summary")); setError(""); }
    catch (e) { setError((e as Error).message); }
  }, []);
  useEffect(() => {
    let live = true;
    void api.request<Summary>("/market-data/summary").then((r) => { if (live) setSummary(r); }).catch((e: Error) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, []);
  useEffect(() => () => { stop.current = true; }, []);

  async function uploadOffices(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]; e.target.value = "";
    if (!file) return;
    setOffices({ busy: true, message: `Uploading ${file.name} and reading the pincode sheet. A large workbook takes a few minutes…` });
    const form = new FormData(); form.append("file", file);
    try {
      const r = await api.request<{ sheet: string; saved: number; skipped: number }>("/market-data/post-offices/import", "POST", form);
      setOffices({ busy: false, message: `Saved ${n(r.saved)} post offices${r.sheet === "CSV" ? "" : ` from the “${r.sheet}” sheet`}${r.skipped ? `; ${n(r.skipped)} rows had no valid pincode or office name and were left out` : ""}.` });
      void load();
    } catch (err) { setOffices({ busy: false, failed: true, message: (err as Error).message }); }
  }

  async function fillPincodes() {
    setFilling({ busy: true, message: "Tidying the places: filling missing pincodes and merging duplicates. This takes a minute or two…" });
    try {
      const r = await api.request<{ from_address: number; from_nearby: number; left_empty: number; merged: number }>("/market-data/outlets/fill-pincodes", "POST", {});
      setFilling({ busy: false, message: `Filled ${n(r.from_address)} pincodes from addresses and ${n(r.from_nearby)} from nearby places. ${n(r.left_empty)} places were left without a pincode, because nothing nearby agreed on one. ${n(r.merged)} duplicate records of the same outlet were merged.` });
      void load();
    } catch (err) { setFilling({ busy: false, failed: true, message: (err as Error).message }); }
  }

  const update = (i: number, change: Partial<FileJob>) => setJobs((all) => all.map((j, k) => k === i ? { ...j, ...change } : j));

  async function uploadOutlets(e: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(e.target.files || []); e.target.value = "";
    if (!files.length) return;
    stop.current = false;
    setJobs(files.map((f) => ({ name: f.name, size: f.size, done: 0, total: 0, saved: 0, skipped: 0, state: "waiting" })));
    for (const [i, file] of files.entries()) {
      if (stop.current) break;
      update(i, { state: "reading" });
      try {
        const rows = csvRows(await file.text());
        const first = rows.next(); const header: string[] = (first.done ? [] : first.value).map((h: string) => h.trim().toLowerCase());
        const missing = COLUMNS.filter((c) => !header.includes(c));
        if (missing.length) throw new Error(`This file has no ${missing.join(" or ")} column. Use the restaurant list format (id, name, kind, cuisines, … url).`);
        const all = Array.from(rows);
        update(i, { state: "saving", total: all.length });
        let saved = 0, skipped = 0;
        for (let at = 0; at < all.length; at += BATCH) {
          if (stop.current) throw new Error("Stopped.");
          const batch = all.slice(at, at + BATCH).map((r) => Object.fromEntries(header.map((h, k) => [h, r[k] ?? ""])));
          const res = await api.request<{ saved: number; skipped: number }>("/market-data/outlets/batch", "POST", { rows: batch });
          saved += res.saved; skipped += res.skipped;
          update(i, { done: Math.min(at + BATCH, all.length), saved, skipped });
        }
        update(i, { state: "done" });
      } catch (err) { update(i, { state: "failed", error: (err as Error).message }); }
    }
    void load();
    if (!stop.current) void fillPincodes();   // tidy straight away: pincodes, duplicates and territory counts
  }

  return <div className="mkd-page">
    <div className="page-heading"><div><p className="eyebrow">PLANNING &amp; ANALYTICS</p><h1>Market data</h1>
      <p className="muted">Upload India Post offices (pincodes) and restaurant and hotel lists. They are the base for sales territories.</p></div></div>
    {error && <p role="alert" className="error-message">{error}</p>}

    <div className="mkd-cards">
      <section className="panel mkd-card" aria-labelledby="mkd-offices">
        <h2 id="mkd-offices"><MapPinned aria-hidden="true" />Pincodes (India Post offices)</h2>
        <p className="muted">An Excel workbook or CSV with the columns CircleName, RegionName, DivisionName, OfficeName, Pincode, OfficeType, Delivery, District, StateName, Latitude, Longitude. In a workbook, the sheet with these columns is found automatically. Uploading again updates existing offices.</p>
        {summary && <dl className="mkd-stats"><div><dt>Post offices</dt><dd>{n(summary.post_offices.offices)}</dd></div><div><dt>Pincodes</dt><dd>{n(summary.post_offices.pincodes)}</dd></div>
          <div><dt>States</dt><dd>{n(summary.post_offices.states)}</dd></div><div><dt>Last updated</dt><dd>{when(summary.post_offices.updated_at)}</dd></div></dl>}
        {summary && <dl className="mkd-stats" aria-label="Pincode areas"><div><dt>Pincode areas with boundaries</dt><dd>{n(summary.pincode_areas.pincodes)}</dd></div>
          <div><dt>{summary.pincode_areas.year ? `Population (${summary.pincode_areas.year} estimate)` : "Population"}</dt><dd>{summary.pincode_areas.pincodes ? n(summary.pincode_areas.population) : "Not loaded yet"}</dd></div></dl>}
        {canLoadPincodes && <label className={`button-primary mkd-file${offices.busy ? " is-busy" : ""}`}><FileSpreadsheet aria-hidden="true" />{offices.busy ? "Uploading…" : "Upload pincode file (.xlsx or .csv)"}
          <input type="file" accept=".xlsx,.csv" hidden disabled={offices.busy} onChange={(e) => void uploadOffices(e)} /></label>}
        {offices.message && <p role={offices.failed ? "alert" : "status"} className={offices.failed ? "error-message" : "mkd-note"}>{offices.message}</p>}
        <p className="muted mkd-small">Pincodes are shared by every company on this server, so only the owner can upload them.</p>
      </section>

      <section className="panel mkd-card" aria-labelledby="mkd-outlets">
        <h2 id="mkd-outlets"><Store aria-hidden="true" />Restaurants and hotels</h2>
        <p className="muted">CSV files with the columns id, name, kind, cuisines, diet, locality, city, state, pincode, address, lat, lon, hours, cost_for_two, price_band, menu_items, url. Choose several files at once (one per city). Uploading again updates places with the same id.</p>
        {summary && <dl className="mkd-stats"><div><dt>Places</dt><dd>{n(summary.outlet_total)}</dd></div><div><dt>Cities</dt><dd>{n(summary.outlets.length)}</dd></div></dl>}
        <label className={`button-primary mkd-file${busy ? " is-busy" : ""}`}><Upload aria-hidden="true" />{busy ? "Uploading…" : "Upload restaurant files (.csv)"}
          <input type="file" accept=".csv" multiple hidden disabled={busy} onChange={(e) => void uploadOutlets(e)} /></label>
        {!!jobs.length && <ul className="mkd-jobs" aria-label="Files">{jobs.map((j) => <li key={j.name} className={`is-${j.state}`}>
          <div className="mkd-job-head"><strong>{j.name}</strong><span>{(j.size / 1048576).toFixed(1)} MB</span></div>
          <progress max={j.total || 1} value={j.state === "done" ? (j.total || 1) : j.done} aria-label={`${j.name} progress`} />
          <small>{j.state === "waiting" ? "Waiting…" : j.state === "reading" ? "Reading the file…" : j.state === "saving" ? `Saving ${n(j.done)} of ${n(j.total)} rows…`
            : j.state === "done" ? `Done: ${n(j.saved)} places saved${j.skipped ? `, ${n(j.skipped)} rows without an id or name left out` : ""}.` : j.error}</small>
        </li>)}</ul>}
        {busy && <button type="button" className="button-secondary" onClick={() => { stop.current = true; }}>Stop after this batch</button>}
      </section>
    </div>

    {summary && summary.outlets.length > 0 && <section className="panel" aria-labelledby="mkd-cities">
      <div className="mkd-section-head"><h2 id="mkd-cities">Places by city</h2>
        {summary.outlet_total > 0 && <button type="button" className="button-secondary" disabled={filling.busy || busy} onClick={() => void fillPincodes()}><MapPinned aria-hidden="true" />{filling.busy ? "Tidying…" : "Tidy places"}</button>}</div>
      <p className="muted mkd-small">Missing pincodes are taken from the address when it has one, otherwise from the nearest places with a known pincode, but only when most of them agree (about 9 in 10 correct in testing). Places where neighbours disagree are left empty. Tidying also merges the same outlet listed twice (same name at the same spot, keeping the most complete record) and recounts territory outlets. It runs by itself after an upload.</p>
      {filling.message && <p role={filling.failed ? "alert" : "status"} className={filling.failed ? "error-message" : "mkd-note"}>{filling.message}</p>}
      <DataTable label="Places by city"><thead><tr><th>City</th><th className="num">Places</th><th className="num">With pincode</th><th className="num">Of which from address</th><th className="num">From nearby places</th><th className="num">Still missing</th><th>Last updated</th></tr></thead>
        <tbody>{summary.outlets.map((c) => <tr key={c.city}><td>{c.city}</td><td className="num">{n(c.count)}</td><td className="num">{n(c.with_pincode)}</td><td className="num">{n(c.from_address)}</td><td className="num">{n(c.from_nearby)}</td><td className="num">{n(c.count - c.with_pincode)}</td><td>{when(c.updated_at)}</td></tr>)}</tbody></DataTable>
    </section>}
  </div>;
}
