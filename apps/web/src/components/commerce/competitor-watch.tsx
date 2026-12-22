/* eslint-disable @next/next/no-img-element -- generated pictures are served privately through the API proxy. */
"use client";
/* Store › Competitor watch: price watch table, new-product suggestions (open in the product editor for approval) and the sites we watch. */
import {useCallback, useEffect, useState} from "react";
import Link from "next/link";
import {AlertTriangle, ArrowDownRight, ArrowUpRight, Bot, CheckCircle2, Clock, ExternalLink, FileUp, Globe, Lightbulb, Play, Plus, ScanSearch, ShieldCheck, Square, Trash2, X} from "lucide-react";
import {api} from "@/lib/api";
import {formatDateTime, formatMoney} from "@/lib/format";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {ReferenceInput} from "@/components/ui/reference-input";
import {ManualPriceForm, PriceImportForm, type SiteOption} from "./competitor-manual";
import "./store-products.css";
import "./competitor-watch.css";

type Run = {id: string; status: string; trigger: string; created_at: string; started_at: string | null; finished_at: string | null; pages_fetched: number; pages_disallowed: number; products_seen: number; price_changes: number; suggestions: number; pictures?: number; stop_requested?: boolean; ai_input_tokens: number; ai_output_tokens: number; message: string; log?: {url: string; outcome: string}[]};
type Site = {id: string; name: string; base_url: string; seed_urls: string[]; include_patterns: string[]; max_pages: number; delay_seconds: number; schedule: string; mode: string; is_active: boolean; terms_confirmed: boolean; notes: string; last_run_at: string | null; next_run_at: string | null; listings: number; last_run: Run | null};
type Price = {id: string; site: string; url: string; name: string; brand: string; pack_size: string; price: string | null; previous_price: string | null; change_percent: number | null; currency: string; price_unit: string; availability: string; source: string; last_seen_at: string; match: {product_id: string; name: string; code: string; list_price: string; confirmed: boolean} | null};
type Suggestion = {id: string; has_picture: boolean; status: string; draft: {name: string; short_description: string; description: string; written_by: string; image_prompt: string; pack_size: string}; created_at: string; source: {site: string; url: string; name: string; brand: string; price: string | null; currency: string; price_unit: string; pack_size: string}};
type Page<T> = {items: T[]; total: number; page: number; page_size: number};
type Status = {ai_configured: boolean; provider: "openai" | "anthropic" | null; model: string; embeddings: boolean; pictures: boolean; image_model: string; scheduler_enabled: boolean};

const AVAIL: Record<string, string> = {in_stock: "In stock", out_of_stock: "Out of stock", preorder: "Pre-order", backorder: "Backorder", limited: "Limited", unknown: "—"};
const SOURCE: Record<string, [string, string]> = {ai: ["AI", "Read by AI from the product page"], "ai-list": ["List", "Read by AI from a listing page"], manual: ["Manual", "Entered by hand"]};
const MODES: Record<string, string> = {html: "Reads pages", browser: "Reads with a browser", manual: "Manual only"};
const blankSite = {name: "", base_url: "", seed_urls: "", include_patterns: "", max_pages: 40, delay_seconds: 10, schedule: "weekly", mode: "html", is_active: true, terms_confirmed: false, notes: ""};

export function CompetitorWatch() {
  const [tab, setTab] = useState<"prices" | "suggestions" | "sites">("prices");
  const [newSiteUrl, setNewSiteUrl] = useState(""); const [priceSite, setPriceSite] = useState("");
  const [status, setStatus] = useState<Status | null>(null); const [error, setError] = useState<unknown>(null); const [notice, setNotice] = useState("");
  useEffect(() => { void api.request<Status>("/competitor-watch/status").then(setStatus).catch(setError); }, []);
  return <div className="spx-page cw">
    <Link className="spx-back" href="/admin/agents">← AI agents</Link>
    <div className="page-heading"><div><p className="eyebrow">BUSINESS INTELLIGENCE · AI AGENTS</p><h1>Competitor watch</h1>
      <p className="muted">Visits the competitor sites you choose on a schedule, politely and within each site&apos;s robots.txt, and records facts and prices only. New products become drafts in our own words that you approve in the product editor.</p></div>
      <Link className="button-secondary" href="/commerce/products">Store products</Link></div>
    {status && !status.ai_configured && <p className="cw-banner"><Bot aria-hidden="true"/><span><strong>AI is not connected yet.</strong> Prices are still collected from pages that publish standard product data. To read other pages, write drafts and create pictures, add <code>OPENAI_API_KEY</code> (or <code>ANTHROPIC_API_KEY</code>) to the server <code>.env</code> and restart the API.</span></p>}
    {status?.ai_configured && <p className="cw-ai-status"><Bot aria-hidden="true"/>AI: {status.provider === "openai" ? "OpenAI" : "Anthropic Claude"} · {status.model}{status.embeddings && " · matching by meaning"}{status.pictures ? ` · pictures with ${status.image_model}` : " · no pictures"}</p>}
    <ErrorMessage error={error}/>{notice && <p role="status" className="success-notice">{notice}</p>}
    <div className="spx-chips cw-tabs" role="tablist" aria-label="Competitor watch">{([["prices", "Price watch"], ["suggestions", "Suggested products"], ["sites", "Sites & runs"]] as const).map(([k, l]) => <button key={k} role="tab" type="button" aria-selected={tab === k} onClick={() => { setTab(k); setError(null); setNotice(""); }}>{l}</button>)}</div>
    {tab === "prices" && <Prices onError={setError} onNotice={setNotice} addForSite={priceSite} onUsedSite={() => setPriceSite("")} onAddSite={(url) => { setNewSiteUrl(url); setNotice(""); setError(null); setTab("sites"); }}/>}
    {tab === "suggestions" && <Suggestions onError={setError}/>}
    {tab === "sites" && <Sites onError={setError} onNotice={setNotice} initialUrl={newSiteUrl} onUsedInitial={() => setNewSiteUrl("")} onAddPrices={(id) => { setPriceSite(id); setNotice(""); setError(null); setTab("prices"); }}/>}
  </div>;
}

function Prices({onError, onNotice, onAddSite, addForSite = "", onUsedSite}: {onError: (e: unknown) => void; onNotice: (m: string) => void; onAddSite: (url: string) => void; addForSite?: string; onUsedSite?: () => void}) {
  const [data, setData] = useState<Page<Price> | null>(null); const [q, setQ] = useState(""); const [query, setQuery] = useState(""); const [state, setState] = useState("all"); const [page, setPage] = useState(1); const [refresh, setRefresh] = useState(0);
  const [matching, setMatching] = useState<string | null>(null);
  const [sites, setSites] = useState<SiteOption[] | null>(null); const [panel, setPanel] = useState<"" | "add" | "import">(addForSite ? "add" : ""); const [panelSite] = useState(addForSite);
  const [editing, setEditing] = useState<{id: string; price: string; availability: string} | null>(null);
  useEffect(() => { void api.request<SiteOption[]>("/competitor-watch/sites").then(setSites).catch(onError); if (addForSite) onUsedSite?.(); }, [onError]); // eslint-disable-line react-hooks/exhaustive-deps
  const done = (msg: string) => { setPanel(""); onNotice(msg); setRefresh(n => n + 1); };
  async function savePrice() { if (!editing) return; try { await api.request(`/competitor-watch/prices/${editing.id}`, "PUT", {price: editing.price.trim() ? editing.price.replace(/[₹,\s]/g, "") : null, availability: editing.availability}); setEditing(null); setRefresh(n => n + 1); } catch (e) { onError(e); } }
  async function removePrice(r: Price) { if (!window.confirm(`Remove ${r.name} from price watch, with its price history?`)) return; try { await api.request(`/competitor-watch/prices/${r.id}`, "DELETE"); setRefresh(n => n + 1); } catch (e) { onError(e); } }
  useEffect(() => { let live = true; void api.request<Page<Price>>(`/competitor-watch/prices?${new URLSearchParams({q: query, state, page: String(page)})}`).then(r => { if (live) setData(r); }).catch(onError); return () => { live = false; }; }, [query, state, page, refresh, onError]);
  async function match(id: string, product: unknown) { try { await api.request(`/competitor-watch/prices/${id}/match`, "PUT", {product_id: product || null}); setMatching(null); setRefresh(n => n + 1); } catch (e) { onError(e); } }
  return <section className="spx">
    <div className="spx-bar">
      <form className="spx-search" role="search" onSubmit={e => { e.preventDefault(); setQuery(q); setPage(1); }}><ScanSearch aria-hidden="true"/><input aria-label="Search competitor products" placeholder="Search competitor or our product…" value={q} onChange={e => setQ(e.target.value)}/></form>
      <div className="spx-chips" role="group" aria-label="Show">{[["all", "All"], ["changed", "Price changed (30 days)"], ["matched", "Matched to ours"], ["unmatched", "Not in our range"]].map(([k, l]) => <button key={k} type="button" aria-pressed={state === k} onClick={() => { setState(k); setPage(1); }}>{l}</button>)}</div>
      <div className="cw-bar-actions"><button type="button" className="button-secondary" aria-pressed={panel === "import"} onClick={() => setPanel(panel === "import" ? "" : "import")}><FileUp aria-hidden="true"/>Import CSV</button><button type="button" className="button-primary" aria-pressed={panel === "add"} onClick={() => setPanel(panel === "add" ? "" : "add")}><Plus aria-hidden="true"/>Add price</button></div>
    </div>
    {panel && !sites && <p className="muted" role="status">Loading competitors…</p>}
    {panel === "add" && sites && <ManualPriceForm sites={sites} initialSite={panelSite} onDone={done} onCancel={() => setPanel("")} onError={onError}/>}
    {panel === "import" && sites && <PriceImportForm sites={sites} initialSite={panelSite} onDone={done} onCancel={() => setPanel("")} onError={onError}/>}
    {/^https?:\/\/\S+\.\S+/i.test(q.trim()) && <div className="cw-url-hint"><Globe aria-hidden="true"/><span>This search box looks through products already collected. To start watching <b>{q.trim()}</b>, add it as a competitor site.</span><button type="button" className="button-primary" onClick={() => onAddSite(q.trim())}><Plus aria-hidden="true"/>Add as competitor site</button></div>}
    <div className="table-scroll"><table className="spx-table">
      <thead><tr><th>Competitor product</th><th>Site</th><th className="is-num">Their price</th><th className="is-num">Change</th><th>Availability</th><th>Our product</th><th className="is-num">Our list price</th><th>Last seen</th><th aria-label="Actions"/></tr></thead>
      <tbody>{data?.items.map(r => { const diff = r.price && r.match?.list_price && Number(r.match.list_price) ? (Number(r.price) - Number(r.match.list_price)) / Number(r.match.list_price) * 100 : null; return <tr key={r.id}>
        <td>{r.url.startsWith("http") ? <a className="cw-name" href={r.url.split("#")[0]} target="_blank" rel="noopener noreferrer nofollow">{r.name}<ExternalLink aria-hidden="true"/></a> : <span className="cw-name">{r.name}</span>}<small className="cw-sub">{[r.brand, r.pack_size, r.price_unit].filter(Boolean).join(" · ") || "\u00a0"}{SOURCE[r.source] && <span className={`cw-ai is-${r.source}`} title={SOURCE[r.source][1]}>{SOURCE[r.source][0]}</span>}</small></td>
        <td>{r.site}</td>
        <td className="is-num">{editing?.id === r.id ? <input className="cw-price-input" aria-label={`New price for ${r.name}`} inputMode="decimal" autoFocus value={editing.price} onChange={e => setEditing({...editing, price: e.target.value})} onKeyDown={e => { if (e.key === "Enter") void savePrice(); if (e.key === "Escape") setEditing(null); }}/> : r.price ? formatMoney(r.price, r.currency) : "—"}</td>
        <td className="is-num">{r.change_percent == null ? "—" : <span className={`cw-change ${r.change_percent < 0 ? "is-down" : "is-up"}`}>{r.change_percent < 0 ? <ArrowDownRight aria-hidden="true"/> : <ArrowUpRight aria-hidden="true"/>}{Math.abs(r.change_percent)}%</span>}{r.previous_price && <small className="cw-sub">was {formatMoney(r.previous_price, r.currency)}</small>}</td>
        <td>{editing?.id === r.id ? <select aria-label={`Availability of ${r.name}`} value={editing.availability} onChange={e => setEditing({...editing, availability: e.target.value})}>{Object.entries(AVAIL).map(([k, l]) => <option key={k} value={k}>{k === "unknown" ? "Not known" : l}</option>)}</select> : AVAIL[r.availability] || r.availability}</td>
        <td>{matching === r.id ? <div className="cw-match"><ReferenceInput resource="products" label={`Match ${r.name} to our product`} value={r.match?.product_id || null} onChange={v => void match(r.id, v)}/><button type="button" className="button-text" onClick={() => setMatching(null)}><X aria-hidden="true"/></button></div>
          : r.match ? <><Link href={`/commerce/products/${r.match.product_id}`}>{r.match.name}</Link><small className="cw-sub">{r.match.code}{!r.match.confirmed && " · suggested match"} · <button type="button" className="button-text" onClick={() => setMatching(r.id)}>change</button></small></>
          : <button type="button" className="button-text" onClick={() => setMatching(r.id)}>Match to our product</button>}</td>
        <td className="is-num">{r.match?.list_price ? <>{formatMoney(r.match.list_price)}{diff != null && <small className={`cw-sub ${diff < 0 ? "cw-cheaper" : ""}`}>{diff < 0 ? `they are ${Math.abs(diff).toFixed(0)}% cheaper` : `they are ${diff.toFixed(0)}% dearer`}</small>}</> : "—"}</td>
        <td><small>{formatDateTime(r.last_seen_at)}</small></td>
        <td className="cw-row-actions">{editing?.id === r.id ? <><button type="button" className="button-text" onClick={() => void savePrice()}>Save</button><button type="button" className="button-text" onClick={() => setEditing(null)}>Cancel</button></>
          : <><button type="button" className="button-text" onClick={() => setEditing({id: r.id, price: r.price ? String(Number(r.price)) : "", availability: r.availability in AVAIL ? r.availability : "unknown"})}>Update</button><button type="button" className="button-text cw-stop" aria-label={`Remove ${r.name}`} onClick={() => void removePrice(r)}><Trash2 aria-hidden="true"/></button></>}</td></tr>; })}</tbody>
    </table></div>
    {data?.items.length === 0 && <p className="spx-empty"><Globe aria-hidden="true"/>No competitor prices yet. Add a site under Sites &amp; runs and start a run, or add prices by hand with Add price or Import CSV.</p>}
    {data && data.total > data.page_size && <div className="pagination"><button disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page} of {Math.ceil(data.total / data.page_size)} · {data.total} products</span><button disabled={page * data.page_size >= data.total} onClick={() => setPage(page + 1)}>Next</button></div>}
    <p className="cw-note">Our list price is the standard selling price in the Product Master. Customer prices may differ by agreement.</p>
  </section>;
}

function Suggestions({onError}: {onError: (e: unknown) => void}) {
  const [status, setStatus] = useState("pending"); const [data, setData] = useState<Page<Suggestion> | null>(null); const [refresh, setRefresh] = useState(0);
  useEffect(() => { let live = true; void api.request<Page<Suggestion>>(`/competitor-watch/suggestions?status=${status}`).then(r => { if (live) setData(r); }).catch(onError); return () => { live = false; }; }, [status, refresh, onError]);
  async function dismiss(id: string) { try { await api.request(`/competitor-watch/suggestions/${id}/review`, "POST", {status: "dismissed"}); setRefresh(n => n + 1); } catch (e) { onError(e); } }
  return <section className="spx">
    <div className="spx-bar"><div className="spx-chips" role="group" aria-label="Suggestion status">{[["pending", "To review"], ["approved", "Added to catalogue"], ["dismissed", "Dismissed"]].map(([k, l]) => <button key={k} type="button" aria-pressed={status === k} onClick={() => setStatus(k)}>{l}</button>)}</div></div>
    <div className="cw-cards">{data?.items.map(s => <article key={s.id} className="cw-card">
      {s.has_picture && <img className="cw-pic" src={`/api/competitor-watch/suggestions/${s.id}/picture`} alt={`AI picture for ${s.draft.name}`} loading="lazy"/>}
      <header><Lightbulb aria-hidden="true"/><div><h3>{s.draft.name}</h3><small>Seen on {s.source.site}{s.source.price ? ` at ${formatMoney(s.source.price, s.source.currency)}${s.source.price_unit ? ` ${s.source.price_unit}` : ""}` : ""}</small></div>
        <span className={`cw-pill ${s.draft.written_by === "ai" ? "is-ai" : ""}`}>{s.draft.written_by === "ai" ? "Draft written" : "Facts only"}</span></header>
      {s.draft.short_description ? <p>{s.draft.short_description}</p> : <p className="muted">No description yet. Write it in the product editor.</p>}
      <footer>{s.status === "pending" ? <><Link className="button-primary" href={`/commerce/products/new?type=simple&suggestion=${s.id}`}>Open in product editor</Link><button type="button" className="button-secondary" onClick={() => void dismiss(s.id)}>Dismiss</button></> : <span className="muted">{s.status === "approved" ? "Added to the catalogue" : "Dismissed"}</span>}
        <a className="button-text" href={s.source.url} target="_blank" rel="noopener noreferrer nofollow">Source<ExternalLink aria-hidden="true"/></a></footer>
    </article>)}</div>
    {data?.items.length === 0 && <p className="spx-empty"><Lightbulb aria-hidden="true"/>{status === "pending" ? "No suggestions to review. Products we do not stock appear here after a run." : "Nothing here yet."}</p>}
  </section>;
}

function Sites({onError, onNotice, initialUrl = "", onUsedInitial, onAddPrices}: {onError: (e: unknown) => void; onNotice: (m: string) => void; initialUrl?: string; onUsedInitial?: () => void; onAddPrices: (siteId: string) => void}) {
  const [sites, setSites] = useState<Site[] | null>(null); const [editing, setEditing] = useState<(typeof blankSite & {id?: string}) | null>(null); const [busy, setBusy] = useState(false);
  const [runs, setRuns] = useState<Page<Run> | null>(null); const [detail, setDetail] = useState<Run | null>(null);
  const load = useCallback(() => { void api.request<Site[]>("/competitor-watch/sites").then(setSites).catch(onError); void api.request<Page<Run>>("/competitor-watch/runs").then(setRuns).catch(onError); }, [onError]);
  useEffect(() => { load(); const t = setInterval(load, 15000); return () => clearInterval(t); }, [load]);
  useEffect(() => { if (!initialUrl) return; let origin = initialUrl, seeds = ""; try { const u = new URL(initialUrl); origin = u.origin; seeds = u.pathname.length > 1 ? initialUrl : ""; } catch { /* keep as typed */ }
    const name = origin.replace(/^https?:\/\/(www\.)?/, "").split(".")[0];
    queueMicrotask(() => setEditing({...blankSite, name: name ? name[0].toUpperCase() + name.slice(1) : "", base_url: origin, seed_urls: seeds})); onUsedInitial?.(); }, [initialUrl, onUsedInitial]);
  const edit = (s?: Site) => setEditing(s ? {id: s.id, name: s.name, base_url: s.base_url, seed_urls: s.seed_urls.join("\n"), include_patterns: s.include_patterns.join(", "), max_pages: s.max_pages,
    delay_seconds: s.delay_seconds, schedule: s.schedule, mode: s.mode, is_active: s.is_active, terms_confirmed: s.terms_confirmed, notes: s.notes} : {...blankSite});
  async function save(e: React.FormEvent) {
    e.preventDefault(); if (!editing) return; setBusy(true);
    const body = {...editing, seed_urls: editing.seed_urls.split(/\s+/).filter(Boolean), include_patterns: editing.include_patterns.split(",").map(x => x.trim()).filter(Boolean), id: undefined};
    try { await api.request(editing.id ? `/competitor-watch/sites/${editing.id}` : "/competitor-watch/sites", editing.id ? "PUT" : "POST", body); setEditing(null); onNotice("Site saved."); load(); } catch (x) { onError(x); } finally { setBusy(false); }
  }
  async function stop(r: Run) { try { const out = await api.request<Run>(`/competitor-watch/runs/${r.id}/stop`, "POST", {}); onNotice(out.status === "cancelled" ? "Run cancelled." : "Stopping the run. It finishes the page it is on, then stops."); load(); } catch (x) { onError(x); } }
  async function remove(s: Site) {
    if (!window.confirm(`Remove ${s.name}?

This deletes the site and everything collected from it: ${s.listings} tracked products, their price history, run logs and any product suggestions (with their pictures). Products you already added to the catalogue are kept.

To pause it instead, edit the site and untick Active.`)) return;
    try { const out = await api.request<{suggestions: number}>(`/competitor-watch/sites/${s.id}`, "DELETE"); onNotice(`${s.name} removed${out.suggestions ? ` with ${out.suggestions} suggestion${out.suggestions === 1 ? "" : "s"}` : ""}.`); if (editing?.id === s.id) setEditing(null); load(); } catch (x) { onError(x); }
  }
  async function run(s: Site) { try { await api.request(`/competitor-watch/sites/${s.id}/run`, "POST", {}); onNotice(`Run queued for ${s.name}. It starts within a minute and visits pages slowly, so it can take several minutes.`); load(); } catch (x) { onError(x); } }
  const siteName = (id: string) => sites?.find(s => s.id === id)?.name || "";
  return <section className="spx">
    {editing ? <form className="cw-form" onSubmit={e => void save(e)}>
      <h2>{editing.id ? `Edit ${editing.name}` : "Add a competitor site"}</h2>
      <div className="cw-grid">
        <label>Name<input required minLength={2} maxLength={120} value={editing.name} onChange={e => setEditing({...editing, name: e.target.value})}/></label>
        <label>Site address<input required placeholder="https://www.example.com" value={editing.base_url} onChange={e => setEditing({...editing, base_url: e.target.value})}/></label>
        <fieldset className="cw-modes is-wide"><legend>How to collect prices</legend>{([["html", "Read pages", "Fast and light. For normal shops whose pages contain the products."], ["browser", "Read with a browser", "For sites built with JavaScript (pages show “Loading…”). Slower and heavier: keep long delays and few pages."], ["manual", "Manual only", "Never visited. You add or import this competitor’s prices yourself."]] as const).map(([k, l, d]) => <label key={k} className={editing.mode === k ? "is-on" : ""}><input type="radio" name="cw-mode" value={k} checked={editing.mode === k} onChange={() => setEditing({...editing, mode: k, ...(k === "browser" && editing.delay_seconds < 20 ? {delay_seconds: 20} : {}), ...(k === "browser" && editing.max_pages > 20 ? {max_pages: 20} : {})})}/><span><strong>{l}</strong><small>{d}</small></span></label>)}</fieldset>
        {editing.mode !== "manual" && <>
        <label className="is-wide">Start pages <small>One per line: a sitemap (…/sitemap.xml) or category pages. Blank uses the home page.</small><textarea rows={3} value={editing.seed_urls} onChange={e => setEditing({...editing, seed_urls: e.target.value})}/></label>
        <label className="is-wide">Product page addresses contain <small>Comma-separated, e.g. /product/, /p/. Blank uses common patterns.</small><input value={editing.include_patterns} onChange={e => setEditing({...editing, include_patterns: e.target.value})}/></label>
        <label>Pages per run<input type="number" min={1} max={500} value={editing.max_pages} onChange={e => setEditing({...editing, max_pages: Number(e.target.value)})}/></label>
        <label>Seconds between requests<input type="number" min={5} max={300} value={editing.delay_seconds} onChange={e => setEditing({...editing, delay_seconds: Number(e.target.value)})}/><small>At least 5. A longer Crawl-delay in robots.txt always wins.</small></label>
        <label>Schedule<select value={editing.schedule} onChange={e => setEditing({...editing, schedule: e.target.value})}><option value="weekly">Weekly</option><option value="daily">Daily</option><option value="monthly">Monthly</option><option value="manual">Only when I run it</option></select></label>
        <label className="cw-check"><input type="checkbox" checked={editing.is_active} onChange={e => setEditing({...editing, is_active: e.target.checked})}/>Active</label>
        <label className="cw-check is-wide cw-terms"><input type="checkbox" checked={editing.terms_confirmed} onChange={e => setEditing({...editing, terms_confirmed: e.target.checked})}/><span><ShieldCheck aria-hidden="true"/>I have read this site&apos;s terms of use and they allow automated collection of product facts and prices. <small>Required before any run. robots.txt is always obeyed as well, and descriptions and photos are never copied.</small></span></label>
        </>}
        <label className="is-wide">Notes<textarea rows={2} maxLength={2000} value={editing.notes} onChange={e => setEditing({...editing, notes: e.target.value})}/></label>
      </div>
      <div className="form-actions"><button className="button-primary" disabled={busy}>{busy ? "Saving…" : "Save site"}</button><button type="button" className="button-secondary" onClick={() => setEditing(null)}>Cancel</button></div>
    </form> : <div className="spx-bar"><button type="button" className="button-primary" onClick={() => edit()}><Plus aria-hidden="true"/>Add competitor site</button></div>}

    <div className="cw-sites">{sites?.map(s => <article key={s.id} className={`cw-site${s.is_active ? "" : " is-off"}`}>
      <header><Globe aria-hidden="true"/><div><h3>{s.name}</h3><a href={s.base_url} target="_blank" rel="noopener noreferrer nofollow">{s.base_url}</a></div><span className={`cw-mode-pill is-${s.mode}`}>{MODES[s.mode] || s.mode}</span></header>
      <dl><div><dt>Schedule</dt><dd>{s.schedule === "manual" ? "Manual" : s.schedule[0].toUpperCase() + s.schedule.slice(1)}</dd></div><div><dt>Products tracked</dt><dd>{s.listings}</dd></div>
        <div><dt>Last run</dt><dd>{s.last_run_at ? formatDateTime(s.last_run_at) : "Never"}</dd></div><div><dt>Next run</dt><dd>{s.next_run_at ? formatDateTime(s.next_run_at) : "—"}</dd></div></dl>
      {!s.terms_confirmed && s.mode !== "manual" && <p className="cw-warn"><AlertTriangle aria-hidden="true"/>Confirm the site&apos;s terms before it can run.</p>}
      {s.last_run && <RunBadge run={s.last_run}/>}
      <footer>{s.last_run && (s.last_run.status === "queued" || s.last_run.status === "running")
          ? <button type="button" className="button-secondary cw-stop" disabled={!!s.last_run.stop_requested} onClick={() => void stop(s.last_run!)}><Square aria-hidden="true"/>{s.last_run.stop_requested ? "Stopping…" : "Stop run"}</button>
          : s.mode === "manual" ? <button type="button" className="button-secondary" onClick={() => onAddPrices(s.id)}><Plus aria-hidden="true"/>Add prices</button>
          : <button type="button" className="button-secondary" disabled={!s.terms_confirmed} onClick={() => void run(s)}><Play aria-hidden="true"/>Run now</button>}
        <button type="button" className="button-text" onClick={() => edit(s)}>Edit</button>
        <button type="button" className="button-text cw-remove" onClick={() => void remove(s)}><Trash2 aria-hidden="true"/>Remove</button></footer>
    </article>)}</div>
    {sites?.length === 0 && !editing && <p className="spx-empty"><Globe aria-hidden="true"/>No competitor sites yet.</p>}

    {runs && runs.items.length > 0 && <><h3 className="cw-h3">Recent runs</h3><div className="table-scroll"><table className="spx-table">
      <thead><tr><th>Site</th><th>Status</th><th>Started</th><th className="is-num">Pages</th><th className="is-num">Blocked by robots</th><th className="is-num">Products</th><th className="is-num">Price changes</th><th className="is-num">Drafts</th><th className="is-num">Pictures</th><th className="is-num">AI tokens</th><th/></tr></thead>
      <tbody>{runs.items.map(r => <tr key={r.id}><td>{siteName((r as Run & {site_id: string}).site_id)}</td><td><RunBadge run={r} compact/></td><td>{r.started_at ? formatDateTime(r.started_at) : <span className="muted">Waiting</span>}</td>
        <td className="is-num">{r.pages_fetched}</td><td className="is-num">{r.pages_disallowed}</td><td className="is-num">{r.products_seen}</td><td className="is-num">{r.price_changes}</td><td className="is-num">{r.suggestions}</td><td className="is-num">{r.pictures ?? 0}</td><td className="is-num">{(r.ai_input_tokens + r.ai_output_tokens).toLocaleString("en-IN")}</td>
        <td className="cw-row-actions">{(r.status === "queued" || r.status === "running") && <button type="button" className="button-text cw-stop" disabled={!!r.stop_requested} onClick={() => void stop(r)}>{r.stop_requested ? "Stopping…" : "Stop"}</button>}<button type="button" className="button-text" onClick={() => void api.request<Run>(`/competitor-watch/runs/${r.id}`).then(setDetail).catch(onError)}>Request log</button></td></tr>)}</tbody></table></div></>}
    {detail && <div className="cw-log"><header><h3>Request log</h3><button type="button" className="button-text" onClick={() => setDetail(null)}><X aria-hidden="true"/>Close</button></header>{detail.message && <p>{detail.message}</p>}
      <ol>{detail.log?.map((e, i) => <li key={i}><code>{e.url}</code><span>{e.outcome}</span></li>)}</ol></div>}
  </section>;
}

function RunBadge({run, compact}: {run: Run; compact?: boolean}) {
  const icon = run.status === "completed" ? <CheckCircle2 aria-hidden="true"/> : run.status === "blocked" || run.status === "failed" ? <AlertTriangle aria-hidden="true"/> : <Clock aria-hidden="true"/>;
  const label = {queued: "Queued", running: run.stop_requested ? "Stopping…" : "Running…", completed: "Completed", blocked: "Blocked", failed: "Failed", cancelled: "Stopped"}[run.status] || run.status;
  return <span className={`cw-run is-${run.status}`} title={run.message}>{icon}{label}{!compact && run.status === "completed" && ` · ${run.products_seen} products, ${run.price_changes} price changes`}{!compact && run.message && run.status !== "completed" && ` · ${run.message}`}</span>;
}
