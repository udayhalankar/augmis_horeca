"use client";
/* Administration › AI agents › Supplier finder: searches, leads with sourced evidence, one invitation per supplier, opt-outs. */
import {useCallback, useEffect, useState} from "react";
import Link from "next/link";
import {AlertTriangle, BadgeCheck, Building2, Check, ChevronDown, Copy, ExternalLink, FileSearch, Globe, Mail, MapPin, Pencil, Phone, Plus, Search, Send, ShieldCheck, Square, Trash2, User, X} from "lucide-react";
import {api} from "@/lib/api";
import {formatDateTime} from "@/lib/format";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {RecordHistory} from "@/components/masters/record-history";
import "../commerce/store-products.css";
import "./supplier-finder.css";

type Src = {source: string};
type Gst = Src & {gstin: string; valid: boolean; state: string; state_matches: boolean | null; problem: string};
type Lead = {id: string; company_name: string; website: string; domain: string; city: string; state: string; summary: string; supplies: string[]; business_type: string;
  fit: number; score: number; reasons: string[]; gstins: Gst[]; fssai: (Src & {number: string})[]; certifications: (Src & {name: string})[];
  emails: (Src & {email: string; kind: string})[]; phones: (Src & {phone: string})[]; sources: {url: string; note: string}[]; pages_checked: string[];
  contact_persons: (Src & {name: string; designation: string})[]; address: string; pincode: string; year_established: string;
  products: {name: string; category: string; specs: string; url: string}[];
  status: string; duplicate_supplier_id: string | null; invite_email: string; invite_channel: string; invited_at: string | null; followed_up_at?: string | null; registered_at?: string | null; note: string; created_at: string};
type Mailer = {counts: Record<string, number>; ready: number; no_address: number; submitted: number; follow_ups_due: number; sent_today: number; daily_cap: number; follow_up_days: number;
  mail_enabled: boolean; site_ready: boolean; site_address: string};
type BulkResult = {sent: {id: string; name: string; to: string}[]; skipped: {id: string; name?: string; reason: string}[]; left_today: number};
type SearchRow = {id: string; categories: string[]; area: string; keywords: string; max_leads: number; status: string; stop_requested: boolean; created_at: string; started_at: string | null; finished_at: string | null;
  candidates: number; leads_created: number; duplicates: number; sites_checked: number; web_searches: number; ai_input_tokens: number; ai_output_tokens: number; message: string; log?: {step: string; detail: string; url?: string; sources?: string[]; requests?: {url: string; outcome: string}[]}[]};
type Status = {search_ready: boolean; search_provider: string; model: string; max_searches: number; mail_enabled: boolean; registration_ready: boolean; registration_link: string};
type Page<T> = {items: T[]; total: number; page: number; page_size: number; counts?: Record<string, number>};

const STATUS: [string, string][] = [["new", "To review"], ["approved", "Approved"], ["invited", "Invited"], ["registered", "Registered"], ["duplicate", "Already suppliers"], ["rejected", "Rejected"], ["opted_out", "Opted out"], ["all", "All"]];
const short = (url: string) => url.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "");

export function SupplierFinder() {
  const [tab, setTab] = useState<"leads" | "coverage" | "searches" | "optouts">("leads");
  const [status, setStatus] = useState<Status | null>(null); const [error, setError] = useState<unknown>(null); const [notice, setNotice] = useState("");
  const [coverage, setCoverage] = useState<CoverageData | null>(null); 
  // Links from the territory planner open the list for one city: ?city=Surat. The leads list renders only after a fetch, so this cannot change server markup.
  const [place, setPlace] = useState(() => { const p = new URLSearchParams(typeof window === "undefined" ? "" : window.location.search); return {city: p.get("city") || "", group: p.get("group") || ""}; });
  useEffect(() => { void api.request<Status>("/supplier-finder/status").then(setStatus).catch(setError); }, []);
  useEffect(() => { void api.request<CoverageData>("/supplier-finder/coverage").then(setCoverage).catch(setError); }, []);
  const go = (t: typeof tab) => { setTab(t); setError(null); setNotice(""); };
  const pick = (city: string, group = "") => { setPlace({city, group}); go("leads"); };
  return <div className="spx-page sf">
    <Link className="spx-back" href="/admin/agents">← AI agents</Link>
    <div className="page-heading"><div><p className="eyebrow">BUSINESS INTELLIGENCE · AI AGENTS</p><h1>Supplier finder</h1>
      <p className="muted">Searches the web for suppliers by category and area, then reads each company&apos;s own website to check its GSTIN, FSSAI licence, certifications and published business contacts. Every fact links to the page it came from. Nothing is sent until you approve a lead, and each supplier is invited only once.</p></div></div>
    {status && <div className="sf-readiness">
      <span className={status.search_ready ? "is-ok" : "is-bad"}>{status.search_ready ? <Check aria-hidden="true"/> : <AlertTriangle aria-hidden="true"/>}{status.search_ready ? `Web search: ${status.search_provider === "gemini" ? "Gemini with Google Search" : "OpenAI"} ${status.model} (max ${status.max_searches} searches per run)` : "Web search needs OPENAI_API_KEY or GEMINI_API_KEY in the server .env"}</span>
      <span className={status.registration_ready ? "is-ok" : "is-bad"}>{status.registration_ready ? <Check aria-hidden="true"/> : <AlertTriangle aria-hidden="true"/>}{status.registration_ready ? "Supplier self-registration is open" : <>Supplier self-registration is off. <Link href="/onboarding">Turn it on</Link> before inviting.</>}</span>
      <span className={status.mail_enabled ? "is-ok" : "is-warn"}>{status.mail_enabled ? <Check aria-hidden="true"/> : <Mail aria-hidden="true"/>}{status.mail_enabled ? "Invitations are e-mailed by the system" : "E-mail is not set up: you copy each invitation and send it yourself"}</span>
    </div>}
    <ErrorMessage error={error}/>{notice && <p role="status" className="success-notice">{notice}</p>}
    <div className="spx-chips sf-tabs" role="tablist" aria-label="Supplier finder">{([["leads", "Supplier leads"], ["coverage", "Coverage"], ["searches", "Searches"], ["optouts", "Opt-outs"]] as const).map(([k, l]) => <button key={k} role="tab" type="button" aria-selected={tab === k} onClick={() => go(k)}>{l}</button>)}</div>
    {tab === "leads" && status && <Leads status={status} cities={coverage?.cities ?? []} groups={coverage?.groups ?? []} place={place} onPlace={setPlace} onError={setError} onNotice={setNotice}/>}
    {tab === "coverage" && <Coverage data={coverage} onPick={pick}/>}
    {tab === "searches" && <Searches ready={!!status?.search_ready} onError={setError} onNotice={setNotice} onLeads={() => go("leads")}/>}
    {tab === "optouts" && <OptOuts onError={setError} onNotice={setNotice}/>}
  </div>;
}

function Leads({status, cities, groups, place, onPlace, onError, onNotice}: {status: Status; cities: CoverageRow[]; groups: string[]; place: {city: string; group: string};
  onPlace: (p: {city: string; group: string}) => void; onError: (e: unknown) => void; onNotice: (m: string) => void}) {
  const [filter, setFilter] = useState("new"); const [q, setQ] = useState(""); const [query, setQuery] = useState(""); const [page, setPage] = useState(1);
  const [data, setData] = useState<Page<Lead> | null>(null); const [refresh, setRefresh] = useState(0);
  const {city, group} = place;
  useEffect(() => { let live = true; void api.request<Page<Lead>>(`/supplier-finder/leads?${new URLSearchParams({status: filter, q: query, city, group, page: String(page)})}`).then(r => { if (live) setData(r); }).catch(onError); return () => { live = false; }; }, [filter, query, city, group, page, refresh, onError]);
  const [selected, setSelected] = useState<string[]>([]);
  const [mailer, setMailer] = useState<Mailer | null>(null); const [busy, setBusy] = useState(false); const [result, setResult] = useState<BulkResult | null>(null);
  useEffect(() => { void api.request<Mailer>("/supplier-finder/mailer").then(setMailer).catch(onError); }, [refresh, onError]);
  const reload = () => { setRefresh(n => n + 1); setSelected([]); };
  const toggle = (id: string) => setSelected(x => x.includes(id) ? x.filter(y => y !== id) : [...x, id]);
  const pageIds = (data?.items ?? []).filter(l => filter === "new" ? l.status === "new" : l.status === "approved").map(l => l.id);
  async function bulk(path: string, body: unknown, done: (r: never) => string) {
    setBusy(true); setResult(null);
    try { const r = await api.request<never>(path, "POST", body); onNotice(done(r)); if ((r as BulkResult).sent) setResult(r); reload(); } catch (e) { onError(e); } finally { setBusy(false); }
  }
  const left = mailer ? Math.max(0, mailer.daily_cap - mailer.sent_today) : 0;
  const canMail = !!mailer && mailer.mail_enabled && mailer.site_ready && status.registration_ready;
  return <section className="spx">
    {mailer && <div className="sf-mailer">
      <h3><Mail aria-hidden="true"/>Supplier mailer</h3>
      <p className="muted">Approved {mailer.counts.approved ?? 0} ({mailer.ready} with an address to e-mail{mailer.no_address ? `, ${mailer.no_address} without` : ""}) · invited {mailer.counts.invited ?? 0} · registered {mailer.counts.registered ?? 0}
        {mailer.submitted ? ` (${mailer.submitted} submitted)` : ""} · opted out {mailer.counts.opted_out ?? 0} · reminders due {mailer.follow_ups_due} · e-mails today {mailer.sent_today} of {mailer.daily_cap}</p>
      {!mailer.site_ready && <p className="sf-warn" role="alert"><AlertTriangle aria-hidden="true"/>E-mail links would point to {mailer.site_address}, which only works on this computer. Set the public site address (FRONTEND_BASE_URL) on the server before e-mailing suppliers.</p>}
      <p className="sf-none">Each supplier is e-mailed once at an address published on its own website, with one reminder after {mailer.follow_up_days} days if it has not registered. Opt-outs, unsubscribes and bounced addresses are never mailed. The daily limit protects the sending domain&apos;s reputation; raise it slowly.</p>
      <div className="form-actions">
        {filter === "new" && <><button type="button" className="button-secondary" disabled={busy || !pageIds.length} onClick={() => setSelected(pageIds)}>Select all on this page</button>
          <button type="button" className="button-primary" disabled={busy || !selected.length} onClick={() => void bulk("/supplier-finder/leads/bulk-review", {ids: selected, status: "approved"}, (r: {changed: number; skipped: number}) => `${r.changed} approved${r.skipped ? `, ${r.skipped} left as they were` : ""}.`)}><Check aria-hidden="true"/>Approve {selected.length || ""} selected</button>
          <button type="button" className="button-text" disabled={busy || !selected.length} onClick={() => void bulk("/supplier-finder/leads/bulk-review", {ids: selected, status: "rejected"}, (r: {changed: number}) => `${r.changed} rejected.`)}><X aria-hidden="true"/>Reject selected</button></>}
        {filter === "approved" && <><button type="button" className="button-secondary" disabled={busy || !pageIds.length} onClick={() => setSelected(pageIds.slice(0, left))}>Select up to today&apos;s limit ({left})</button>
          <button type="button" className="button-primary" disabled={busy || !selected.length || !canMail} onClick={() => { if (window.confirm(`E-mail the invitation to ${selected.length} supplier(s)? This sends real e-mails and cannot be undone.`)) void bulk("/supplier-finder/leads/bulk-invite", {ids: selected}, (r: BulkResult) => `${r.sent.length} invitation(s) e-mailed${r.skipped.length ? `, ${r.skipped.length} skipped` : ""}. ${r.left_today} left today.`); }}><Send aria-hidden="true"/>E-mail invitations to {selected.length || ""} selected</button></>}
        {mailer.follow_ups_due > 0 && <button type="button" className="button-secondary" disabled={busy || !canMail} onClick={() => { if (window.confirm(`Send the one reminder to up to ${Math.min(left, mailer.follow_ups_due)} supplier(s)? This sends real e-mails.`)) void bulk("/supplier-finder/leads/follow-ups", {}, (r: {sent: number; skipped: number}) => `${r.sent} reminder(s) sent${r.skipped ? `, ${r.skipped} skipped` : ""}.`); }}><Mail aria-hidden="true"/>Send reminders ({mailer.follow_ups_due} due)</button>}
      </div>
      {result && !!result.skipped.length && <details className="sf-none"><summary>{result.skipped.length} skipped</summary><ul>{result.skipped.map(x => <li key={x.id}>{x.name ?? x.id}: {x.reason}</li>)}</ul></details>}
    </div>}
    <div className="spx-bar">
      <form className="spx-search" role="search" onSubmit={e => { e.preventDefault(); setQuery(q); setPage(1); }}><Search aria-hidden="true"/><input aria-label="Search leads" placeholder="Company, website, city…" value={q} onChange={e => setQ(e.target.value)}/></form>
      <label className="sf-pick">City<select value={city} onChange={e => { onPlace({city: e.target.value, group}); setPage(1); }}><option value="">All cities</option>
        {(city && !cities.some(c => c.city === city) ? [{city, grade: "", leads: 0} as CoverageRow, ...cities] : cities).map(c => <option key={c.city} value={c.city}>{c.city}{c.grade ? ` (${c.grade})` : ""}{` · ${c.leads}`}</option>)}</select></label>
      <label className="sf-pick">Products<select value={group} onChange={e => { onPlace({city, group: e.target.value}); setPage(1); }}><option value="">All products</option>
        {(group && !groups.includes(group) ? [group, ...groups] : groups).map(g => <option key={g}>{g}</option>)}</select></label>
      <div className="spx-chips" role="group" aria-label="Lead status">{STATUS.map(([k, l]) => <button key={k} type="button" aria-pressed={filter === k} onClick={() => { setFilter(k); setPage(1); }}>{l}{k !== "all" && data?.counts?.[k] ? <b className="sf-count">{data.counts[k]}</b> : null}</button>)}</div>
    </div>
    <div className="sf-leads">{data?.items.map(l => <LeadCard key={l.id} lead={l} status={status} onError={onError} onNotice={onNotice} onChanged={reload}
      selectable={(filter === "new" && l.status === "new") || (filter === "approved" && l.status === "approved")} selected={selected.includes(l.id)} onToggle={() => toggle(l.id)}/>)}</div>
    {data?.items.length === 0 && <p className="spx-empty"><FileSearch aria-hidden="true"/>{filter === "new" ? "No leads to review. Start a search on the Searches tab." : "Nothing here."}</p>}
    {data && data.total > data.page_size && <div className="pagination"><button disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page} of {Math.ceil(data.total / data.page_size)}</span><button disabled={page * data.page_size >= data.total} onClick={() => setPage(page + 1)}>Next</button></div>}
  </section>;
}

const lines = (v: string) => v.split("\n").map(x => x.trim()).filter(Boolean);

/** Correct what was read from the supplier's website. Kept facts keep their source page; new ones are marked as entered by hand. */
function LeadEditor({lead: l, onDone, onError}: {lead: Lead; onDone: (saved?: string) => void; onError: (e: unknown) => void}) {
  const [f, setF] = useState({company_name: l.company_name, website: l.website, city: l.city, state: l.state, address: l.address, pincode: l.pincode, business_type: l.business_type,
    supplies: l.supplies.join("\n"), emails: l.emails.map(e => e.email).join("\n"), phones: l.phones.map(p => p.phone).join("\n"),
    people: l.contact_persons.map(p => p.designation ? `${p.name} | ${p.designation}` : p.name).join("\n"), products: l.products.map(p => p.name).join("\n")});
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setF({...f, [k]: e.target.value});
  async function save(e: React.FormEvent) {
    e.preventDefault(); setBusy(true);
    try {
      const contact_persons = lines(f.people).map(x => { const [name, ...rest] = x.split("|"); return {name: name.trim(), designation: rest.join("|").trim()}; });
      await api.request(`/supplier-finder/leads/${l.id}`, "PUT", {company_name: f.company_name, website: f.website, city: f.city, state: f.state, address: f.address,
        pincode: f.pincode.trim(), business_type: f.business_type, supplies: lines(f.supplies), emails: lines(f.emails), phones: lines(f.phones), contact_persons, products: lines(f.products)});
      onDone(f.company_name);
    } catch (x) { onError(x); } finally { setBusy(false); }
  }
  return <form className="sf-editor" onSubmit={e => void save(e)}>
    <h3>Edit {l.company_name}</h3>
    <div className="sf-editor-grid">
      <label>Company name<input required minLength={2} maxLength={200} value={f.company_name} onChange={set("company_name")}/></label>
      <label>Website<input maxLength={300} value={f.website} onChange={set("website")} placeholder="https://"/></label>
      <label>Business type<input maxLength={40} value={f.business_type} onChange={set("business_type")} placeholder="manufacturer, distributor, wholesaler…"/></label>
      <label>City<input maxLength={120} value={f.city} onChange={set("city")}/></label>
      <label>State<input maxLength={80} value={f.state} onChange={set("state")}/></label>
      <label>Pincode<input inputMode="numeric" pattern="\d{6}" maxLength={6} value={f.pincode} onChange={set("pincode")}/></label>
      <label className="is-wide">Address<input maxLength={500} value={f.address} onChange={set("address")}/></label>
      <label>E-mail addresses <small>one per line</small><textarea rows={4} value={f.emails} onChange={set("emails")}/></label>
      <label>Phone numbers <small>one per line</small><textarea rows={4} value={f.phones} onChange={set("phones")}/></label>
      <label>Contact persons <small>one per line: Name | Designation</small><textarea rows={4} value={f.people} onChange={set("people")}/></label>
      <label>Product groups <small>one per line</small><textarea rows={4} value={f.supplies} onChange={set("supplies")}/></label>
      <label className="is-wide">Products <small>one per line; delete lines that are not products</small><textarea rows={10} value={f.products} onChange={set("products")}/></label>
    </div>
    <div className="form-actions"><button type="submit" className="button-primary" disabled={busy}><Check aria-hidden="true"/>{busy ? "Saving…" : "Save"}</button>
      <button type="button" className="button-text" disabled={busy} onClick={() => onDone()}>Cancel</button></div>
  </form>;
}

function Evidence({title, children, empty}: {title: string; children: React.ReactNode; empty?: string}) {
  const has = Array.isArray(children) ? children.some(Boolean) : !!children;
  return <div className="sf-ev"><h4>{title}</h4>{has ? children : <p className="sf-none">{empty || "Not published on the pages read"}</p>}</div>;
}

function LeadCard({lead: l, status, onError, onNotice, onChanged, selectable = false, selected = false, onToggle}: {lead: Lead; status: Status; onError: (e: unknown) => void; onNotice: (m: string) => void; onChanged: () => void;
  selectable?: boolean; selected?: boolean; onToggle?: () => void}) {
  const [open, setOpen] = useState(false); const [inviting, setInviting] = useState(false); const [busy, setBusy] = useState(false); const [editing, setEditing] = useState(false);
  const businessEmails = l.emails.filter(e => e.kind === "business");
  const [email, setEmail] = useState((businessEmails[0] || l.emails.find(e => e.kind !== "other"))?.email || "");
  const [preview, setPreview] = useState<{subject: string; body: string} | null>(null);
  async function review(next: "approved" | "rejected" | "new") { setBusy(true); try { await api.request(`/supplier-finder/leads/${l.id}/review`, "POST", {status: next}); onNotice(next === "approved" ? `${l.company_name} approved. Invite it when ready.` : next === "rejected" ? `${l.company_name} rejected.` : `${l.company_name} moved back to review.`); onChanged(); } catch (e) { onError(e); } finally { setBusy(false); } }
  async function openInvite() { setInviting(true); try { setPreview(await api.request(`/supplier-finder/leads/${l.id}/invitation-preview`, "POST", {})); } catch (e) { onError(e); } }
  async function send(channel: "email" | "manual") {
    setBusy(true);
    try {
      const r = await api.request<{invitation: {subject: string; body: string; to: string}}>(`/supplier-finder/leads/${l.id}/invite`, "POST", {email, channel});
      if (channel === "manual") { try { await navigator.clipboard.writeText(`To: ${r.invitation.to}\nSubject: ${r.invitation.subject}\n\n${r.invitation.body}`); } catch { /* clipboard blocked */ } onNotice(`Invitation for ${l.company_name} recorded and copied (with its personal opt-out link). Paste it into an e-mail to ${r.invitation.to}.`); }
      else onNotice(`Invitation e-mailed to ${r.invitation.to}.`);
      setInviting(false); onChanged();
    } catch (e) { onError(e); } finally { setBusy(false); }
  }
  const valid = l.gstins.filter(g => g.valid);
  if (editing) return <article className={`sf-lead is-${l.status}`}><LeadEditor lead={l} onDone={saved => { setEditing(false); if (saved) { onNotice(`${saved} saved.`); onChanged(); } }} onError={onError}/></article>;
  return <article className={`sf-lead is-${l.status}`}>
    <header>
      {selectable && <input type="checkbox" className="sf-select" aria-label={`Select ${l.company_name}`} checked={selected} onChange={() => onToggle?.()}/>}
      <div className="sf-score" title="Evidence score out of 100"><strong>{l.score}</strong><small>score</small></div>
      <div className="sf-title"><h3>{l.company_name}</h3>
        <div className="sf-meta">{l.website ? <a href={l.website} target="_blank" rel="noopener noreferrer nofollow"><Globe aria-hidden="true"/>{short(l.website)}</a> : <span className="sf-warn"><AlertTriangle aria-hidden="true"/>No own website</span>}
          {(l.city || l.state) && <span><MapPin aria-hidden="true"/>{[l.city, l.state].filter(Boolean).join(", ")}</span>}
          {l.business_type && l.business_type !== "unknown" && <span className="sf-pill">{l.business_type}</span>}
          {valid.length > 0 && <span className="sf-pill is-ok"><BadgeCheck aria-hidden="true"/>GSTIN valid</span>}
          {l.fssai.length > 0 && <span className="sf-pill is-ok">FSSAI</span>}
          {l.certifications.slice(0, 3).map(c => <span key={c.name} className="sf-pill">{c.name}</span>)}</div></div>
      <div className="sf-head-actions"><button type="button" className="button-secondary sf-edit" onClick={() => setEditing(true)} aria-label={`Edit ${l.company_name}`}><Pencil aria-hidden="true"/>Edit</button>
        <span className={`sf-status is-${l.status}`}>{STATUS.find(s => s[0] === l.status)?.[1] || l.status}</span></div>
    </header>
    {l.summary && <p className="sf-summary">{l.summary}</p>}
    {l.supplies.length > 0 && <p className="sf-supplies">{l.supplies.join(" · ")}</p>}
    {(l.contact_persons.length > 0 || l.address || l.year_established) && <p className="sf-contacts">
      {l.contact_persons.map(c => <span key={c.name}><User aria-hidden="true"/>{c.name}{c.designation && <small> · {c.designation}</small>}</span>)}
      {l.address && <span><MapPin aria-hidden="true"/>{l.address}</span>}{l.year_established && <span>Since {l.year_established}</span>}</p>}
    {l.note && <p className="sf-note">{l.note}{l.duplicate_supplier_id && <> <Link href="/masters/suppliers">Open suppliers</Link></>}</p>}

    <button type="button" className="sf-toggle" aria-expanded={open} onClick={() => setOpen(!open)}><ChevronDown aria-hidden="true"/>{open ? "Hide evidence" : "Evidence and score"}</button>
    {open && <div className="sf-evidence">
      <Evidence title="GST registration">{l.gstins.map(g => <div key={g.gstin} className={`sf-fact ${g.valid ? "is-ok" : "is-bad"}`}><code>{g.gstin}</code>
        <span>{g.valid ? `Valid format and check digit · ${g.state}${g.state_matches === false ? " (different state from the search)" : ""}` : g.problem}</span>
        <a href={g.source} target="_blank" rel="noopener noreferrer nofollow">source</a>{g.valid && <a href="https://services.gst.gov.in/services/searchtp" target="_blank" rel="noopener noreferrer">check status on the GST portal</a>}</div>)}</Evidence>
      <Evidence title="FSSAI licence">{l.fssai.map(f => <div key={f.number} className="sf-fact"><code>{f.number}</code><a href={f.source} target="_blank" rel="noopener noreferrer nofollow">source</a><a href="https://foscos.fssai.gov.in/" target="_blank" rel="noopener noreferrer">check on FoSCoS</a></div>)}</Evidence>
      <Evidence title="Certifications mentioned">{l.certifications.length > 0 && <div className="sf-chips">{l.certifications.map(c => <a key={c.name} href={c.source} target="_blank" rel="noopener noreferrer nofollow">{c.name}</a>)}</div>}</Evidence>
      <Evidence title="Published contacts">{[...l.emails.map(e => <div key={e.email} className="sf-fact"><Mail aria-hidden="true"/><span>{e.email}</span><span className={`sf-kind is-${e.kind}`}>{e.kind === "business" ? "business" : e.kind === "personal" ? "personal address" : "not for supplier enquiries"}</span><a href={e.source} target="_blank" rel="noopener noreferrer nofollow">source</a></div>),
        ...l.phones.map(p => <div key={p.phone} className="sf-fact"><Phone aria-hidden="true"/><span>{p.phone}</span><a href={p.source} target="_blank" rel="noopener noreferrer nofollow">source</a></div>)]}</Evidence>
      <Evidence title={`Products listed on their site (${l.products.length})`}>{l.products.length > 0 && <div className="table-scroll"><table className="sf-products">
        <thead><tr><th>Product</th><th>Category</th><th>Sizes / price shown</th></tr></thead>
        <tbody>{l.products.map(p => <tr key={p.name + p.url}><td>{p.url ? <a href={p.url} target="_blank" rel="noopener noreferrer nofollow">{p.name}</a> : p.name}</td><td>{p.category}</td><td>{p.specs}</td></tr>)}</tbody></table></div>}</Evidence>
      <Evidence title="Why this score">{l.reasons.length > 0 && <ul className="sf-reasons">{l.reasons.map(r => <li key={r}>{r}</li>)}</ul>}</Evidence>
      <Evidence title="Where it was found and what was read" empty="—">{[...l.sources.map(s => <div key={s.url} className="sf-fact"><Search aria-hidden="true"/><a href={s.url} target="_blank" rel="noopener noreferrer nofollow">{short(s.url)}</a><span>{s.note}</span></div>),
        ...l.pages_checked.map(p => <div key={p} className="sf-fact"><Building2 aria-hidden="true"/><a href={p} target="_blank" rel="noopener noreferrer nofollow">{short(p)}</a><span>page read</span></div>)]}</Evidence>
      <div className="sf-history"><RecordHistory entityType="supplier_leads" entityId={l.id}/></div>
    </div>}

    {inviting && preview && <div className="sf-invite">
      <label>Send to<select value={email} onChange={e => setEmail(e.target.value)}>{l.emails.filter(e => e.kind !== "other").map(e => <option key={e.email} value={e.email}>{e.email}{e.kind === "personal" ? " (personal address)" : ""}</option>)}</select></label>
      <div className="sf-preview"><strong>{preview.subject}</strong><pre>{preview.body}</pre></div>
      <p className="sf-none">Each supplier is invited once. The e-mail carries a personal opt-out link; anyone who opts out is never contacted again.</p>
      <div className="form-actions">{status.mail_enabled && <button type="button" className="button-primary" disabled={busy || !email} onClick={() => void send("email")}><Send aria-hidden="true"/>Send invitation</button>}
        <button type="button" className={status.mail_enabled ? "button-secondary" : "button-primary"} disabled={busy || !email} onClick={() => void send("manual")}><Copy aria-hidden="true"/>Copy and mark as sent</button>
        <button type="button" className="button-text" onClick={() => setInviting(false)}>Cancel</button></div>
    </div>}

    <footer>
      {l.status === "new" && <><button type="button" className="button-primary" disabled={busy} onClick={() => void review("approved")}><Check aria-hidden="true"/>Approve</button><button type="button" className="button-secondary" disabled={busy} onClick={() => void review("rejected")}><X aria-hidden="true"/>Reject</button></>}
      {l.status === "approved" && !inviting && <>{l.emails.some(e => e.kind !== "other") ? <button type="button" className="button-primary" disabled={busy || !status.registration_ready} onClick={() => void openInvite()}><Send aria-hidden="true"/>Invite to register</button>
        : <span className="sf-none">No published e-mail address to invite. Contact them by phone, or reject.</span>}<button type="button" className="button-text" disabled={busy} onClick={() => void review("new")}>Back to review</button></>}
      {l.status === "rejected" && <button type="button" className="button-text" disabled={busy} onClick={() => void review("new")}>Back to review</button>}
      {(l.status === "invited" || l.status === "registered") && <span className="sf-none"><Send aria-hidden="true"/>Invited {l.invited_at ? formatDateTime(l.invited_at) : ""} at {l.invite_email} ({l.invite_channel === "email" ? "e-mailed" : "sent by hand"})
        {l.followed_up_at ? ` · reminder ${formatDateTime(l.followed_up_at)}` : ""}{l.registered_at ? ` · started registering ${formatDateTime(l.registered_at)}` : ""}</span>}
      {l.status === "opted_out" && <span className="sf-none">This supplier asked not to be contacted.</span>}
    </footer>
  </article>;
}

function Searches({ready, onError, onNotice, onLeads}: {ready: boolean; onError: (e: unknown) => void; onNotice: (m: string) => void; onLeads: () => void}) {
  const [rows, setRows] = useState<Page<SearchRow> | null>(null); const [detail, setDetail] = useState<SearchRow | null>(null);
  const [form, setForm] = useState({categories: "", area: "", keywords: "", max_leads: 15}); const [busy, setBusy] = useState(false);
  const load = useCallback(() => { void api.request<Page<SearchRow>>("/supplier-finder/searches").then(setRows).catch(onError); }, [onError]);
  useEffect(() => { load(); const t = setInterval(load, 10000); return () => clearInterval(t); }, [load]);
  async function start(e: React.FormEvent) {
    e.preventDefault(); setBusy(true);
    try { await api.request("/supplier-finder/searches", "POST", {...form, categories: form.categories.split(/[,\n]/).map(s => s.trim()).filter(Boolean)}); onNotice("Search queued. It starts within a minute; each company website is read slowly, so allow a few minutes."); setForm({...form, categories: "", keywords: ""}); load(); }
    catch (x) { onError(x); } finally { setBusy(false); }
  }
  async function stop(s: SearchRow) { try { await api.request(`/supplier-finder/searches/${s.id}/stop`, "POST", {}); load(); } catch (x) { onError(x); } }
  return <section className="spx">
    <form className="sf-form" onSubmit={e => void start(e)}>
      <h2>New supplier search</h2>
      <div className="sf-grid">
        <label className="is-wide">What do you want to buy? <small>Comma-separated, up to 8, e.g. paper cups, bagasse containers, kraft bags</small><input required value={form.categories} onChange={e => setForm({...form, categories: e.target.value})}/></label>
        <label>Area<input required minLength={2} maxLength={160} placeholder="e.g. Mumbai, Maharashtra" value={form.area} onChange={e => setForm({...form, area: e.target.value})}/></label>
        <label>Most leads to collect<input type="number" min={1} max={50} value={form.max_leads} onChange={e => setForm({...form, max_leads: Number(e.target.value)})}/></label>
        <label className="is-wide">Extra requirements <small>(optional) e.g. manufacturers only, FSSAI licensed, minimum order under 5,000 pieces</small><input maxLength={300} value={form.keywords} onChange={e => setForm({...form, keywords: e.target.value})}/></label>
      </div>
      <div className="form-actions"><button className="button-primary" disabled={busy || !ready}><Plus aria-hidden="true"/>{busy ? "Starting…" : "Start search"}</button>{!ready && <span className="sf-none">Needs OPENAI_API_KEY on the server.</span>}</div>
    </form>
    {rows && rows.items.length > 0 && <div className="table-scroll"><table className="spx-table">
      <thead><tr><th>Looking for</th><th>Area</th><th>Status</th><th>Started</th><th className="is-num">Candidates</th><th className="is-num">Sites read</th><th className="is-num">New leads</th><th className="is-num">Already suppliers</th><th className="is-num">Web searches</th><th/></tr></thead>
      <tbody>{rows.items.map(s => <tr key={s.id}><td>{s.categories.join(", ")}{s.keywords && <small className="sf-sub">{s.keywords}</small>}</td><td>{s.area}</td>
        <td><span className={`sf-run is-${s.status}`} title={s.message}>{s.status === "running" && s.stop_requested ? "Stopping…" : {queued: "Queued", running: "Running…", completed: "Completed", failed: "Failed", cancelled: "Stopped"}[s.status] || s.status}</span>{s.message && <small className="sf-sub">{s.message}</small>}</td>
        <td>{s.started_at ? formatDateTime(s.started_at) : <span className="muted">Waiting</span>}</td><td className="is-num">{s.candidates}</td><td className="is-num">{s.sites_checked}</td><td className="is-num">{s.leads_created}</td><td className="is-num">{s.duplicates}</td><td className="is-num">{s.web_searches}</td>
        <td className="sf-row-actions">{(s.status === "queued" || s.status === "running") && <button type="button" className="button-text sf-stop" disabled={s.stop_requested} onClick={() => void stop(s)}><Square aria-hidden="true"/>Stop</button>}
          <button type="button" className="button-text" onClick={() => void api.request<SearchRow>(`/supplier-finder/searches/${s.id}`).then(setDetail).catch(onError)}>Log</button>{s.leads_created > 0 && <button type="button" className="button-text" onClick={onLeads}>Leads</button>}</td></tr>)}</tbody></table></div>}
    {detail && <div className="sf-log"><header><h3>Search log</h3><button type="button" className="button-text" onClick={() => setDetail(null)}><X aria-hidden="true"/>Close</button></header>
      <ol>{detail.log?.map((e, i) => <li key={i}><b>{e.step}</b> {e.detail}{e.url && <> · <a href={e.url} target="_blank" rel="noopener noreferrer nofollow">{short(e.url)}</a></>}
        {e.sources && e.sources.length > 0 && <ul>{e.sources.map(u => <li key={u}><a href={u} target="_blank" rel="noopener noreferrer nofollow">{short(u)}</a></li>)}</ul>}
        {e.requests && <ul>{e.requests.map((r, j) => <li key={j}><code>{short(r.url)}</code> {r.outcome}</li>)}</ul>}</li>)}</ol></div>}
  </section>;
}

type CoverageRow = {city: string; grade: string; territories: number; target: number; leads: number; approved: number; groups: Record<string, number>};
type CoverageData = {groups: string[]; cities: CoverageRow[]; totals: {territories: number; target: number; leads: number; approved: number}};

function Coverage({data, onPick}: {data: CoverageData | null; onPick: (city: string, group?: string) => void}) {
  if (!data) return <p className="muted">Loading coverage…</p>;
  const shown = data.cities.filter(r => r.leads > 0 || r.grade === "A" || r.grade === "B");
  const hidden = data.cities.length - shown.length;
  return <section className="sf-coverage">
    <p className="muted">Supplier leads (new, approved or invited) for each city and product group. Click a city or a number to see those suppliers. Target follows your rule: 2 full-range suppliers for each A or B territory and 1 for each C territory. A lead counts once per product group it supplies. Leads marked &ldquo;National&rdquo; supply across India.</p>
    <p className="sf-coverage-totals"><b>{data.totals.leads}</b> leads, <b>{data.totals.approved}</b> approved, against a target of <b>{data.totals.target}</b> full-range suppliers for <b>{data.totals.territories}</b> territories.</p>
    <div className="table-scroll"><table className="spx-table sf-coverage-table">
      <thead><tr><th scope="col">City</th><th scope="col">Grade</th><th scope="col" className="is-num">Territories</th><th scope="col" className="is-num">Target</th><th scope="col" className="is-num">Leads</th><th scope="col" className="is-num">Approved</th>
        {data.groups.map(g => <th key={g} scope="col" className="is-num">{g}</th>)}</tr></thead>
      <tbody>{shown.map(r => <tr key={r.city}><th scope="row">{r.leads ? <button type="button" className="button-text" onClick={() => onPick(r.city)}>{r.city}</button> : r.city}</th><td>{r.grade || "—"}</td><td className="is-num">{r.territories || "—"}</td><td className="is-num">{r.target || "—"}</td>
        <td className="is-num">{r.leads}</td><td className={`is-num${r.target && r.approved >= r.target ? " is-met" : ""}`}>{r.approved}</td>
        {data.groups.map(g => <td key={g} className={`is-num${r.groups[g] ? "" : " is-gap"}`}>{r.groups[g] ? <button type="button" className="button-text" aria-label={`${r.groups[g]} ${g} suppliers in ${r.city}`} onClick={() => onPick(r.city, g)}>{r.groups[g]}</button> : "·"}</td>)}</tr>)}</tbody>
    </table></div>
    {hidden > 0 && <p className="muted">{hidden} grade C cities with no leads yet are not shown.</p>}
  </section>;
}

function OptOuts({onError, onNotice}: {onError: (e: unknown) => void; onNotice: (m: string) => void}) {
  type Row = {id: string; email: string; domain: string; reason: string; source: string; created_at: string};
  const [rows, setRows] = useState<Row[] | null>(null); const [form, setForm] = useState({email: "", domain: "", reason: ""});
  const load = useCallback(() => { void api.request<Row[]>("/supplier-finder/optouts").then(setRows).catch(onError); }, [onError]);
  useEffect(() => { load(); }, [load]);
  async function add(e: React.FormEvent) { e.preventDefault(); try { await api.request("/supplier-finder/optouts", "POST", form); setForm({email: "", domain: "", reason: ""}); onNotice("Added to the do-not-contact list."); load(); } catch (x) { onError(x); } }
  async function remove(r: Row) { if (!window.confirm(`Allow invitations to ${r.email || r.domain} again?`)) return; try { await api.request(`/supplier-finder/optouts/${r.id}`, "DELETE"); load(); } catch (x) { onError(x); } }
  return <section className="spx">
    <p className="muted">Suppliers who use the opt-out link in an invitation are added here automatically and are never contacted again. You can also add addresses or whole company domains yourself.</p>
    <form className="sf-optout-form" onSubmit={e => void add(e)}><input aria-label="E-mail address" type="email" placeholder="name@company.com" value={form.email} onChange={e => setForm({...form, email: e.target.value})}/>
      <input aria-label="Company domain" placeholder="or company.com" value={form.domain} onChange={e => setForm({...form, domain: e.target.value})}/>
      <input aria-label="Reason" placeholder="Reason (optional)" value={form.reason} onChange={e => setForm({...form, reason: e.target.value})}/>
      <button className="button-secondary"><ShieldCheck aria-hidden="true"/>Add to do-not-contact</button></form>
    <div className="table-scroll"><table className="spx-table"><thead><tr><th>E-mail</th><th>Domain</th><th>Reason</th><th>Added by</th><th>When</th><th/></tr></thead>
      <tbody>{rows?.map(r => <tr key={r.id}><td>{r.email || "—"}</td><td>{r.domain || "—"}</td><td>{r.reason}</td><td>{r.source === "link" ? "The supplier (opt-out link)" : "Our team"}</td><td>{formatDateTime(r.created_at)}</td>
        <td>{r.source === "manual" && <button type="button" className="button-text sf-stop" aria-label={`Remove ${r.email || r.domain}`} onClick={() => void remove(r)}><Trash2 aria-hidden="true"/></button>}</td></tr>)}</tbody></table></div>
    {rows?.length === 0 && <p className="spx-empty"><ShieldCheck aria-hidden="true"/>Nobody has opted out.</p>}
    <p className="sf-none"><ExternalLink aria-hidden="true"/>The invitation opt-out page is public, at /supplier-opt-out/…, with a personal link per supplier.</p>
  </section>;
}
