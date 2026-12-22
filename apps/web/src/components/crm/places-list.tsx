"use client";
// Every restaurant, hotel and other food place in the market data, by city and type, with where each record came from;
// one place at a time (view, edit, add); the do-not-contact list; and the check every mailing list goes through before it is sent.

import { useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import { Ban, Download, ExternalLink, Eye, Mail, MailCheck, Pencil, Phone, Plus, RotateCcw, Search, ShieldCheck, Store, Trash2, Upload } from "lucide-react";
import { RecordHistory } from "@/components/masters/record-history";
import { hasPermission } from "@nexahoreca/shared";
import { api } from "@/lib/api";
import { useSession } from "@/components/session-provider";
import { DataTable, type TableSort } from "@/components/ui/data-table";
import { RecordDialog } from "@/components/ui/record-dialog";
import { FormDialog, FormRow } from "@/components/ui/form-dialog";
import { FormField } from "@/components/ui/form-field";
import { WorkspaceTabs } from "@/components/ui/workspace-tabs";
import "./market-data.css";

type Place = { id: string; name: string; kind: string; cuisines: string; diet: string; locality: string; city: string; state: string; pincode: string | null;
  address: string; latitude: number | null; longitude: number | null; hours: string; cost_for_two: number | null; price_band: number | null; url: string;
  phone: string; email: string; website: string; email_status: string; source: string; edited: boolean; contacts_from?: string; star_class?: string; star_rank?: number; blocked: Record<string, string> };
type PlaceFull = Place & { is_active: boolean; menu_items: string; source_id: string; pincode_source: string; pincode_confidence: number | null; email_checked_at: string | null;
  created_at: string; updated_at: string };
type Places = { total: number; page: number; size: number; kinds: { kind: string; count: number }[]; items: Place[] };
type Summary = { outlets: { city: string; count: number }[]; outlet_total: number };
type Block = { id: string; channel: "email" | "phone"; value: string; reason: string; note: string; source: string; created_at: string };
type Blocks = { total: number; page: number; counts: Record<string, number>; items: Block[] };
type Tab = "places" | "blocks" | "check";

const PAGE = 50;
const n = (v: number | null | undefined) => (v ?? 0).toLocaleString("en-IN");
const KIND: Record<string, string> = { restaurant: "Restaurants", hotel: "Hotels & stays", catering: "Caterers", cafe: "Cafés", "fast-food": "Fast food",
  bakery: "Bakeries", sweets: "Sweet shops", bar: "Bars", "food-court": "Food courts", "cloud-kitchen": "Cloud kitchens", dhaba: "Dhabas", other: "Other" };
const ONE: Record<string, string> = { restaurant: "Restaurant", hotel: "Hotel / stay", catering: "Caterer", cafe: "Café", "fast-food": "Fast food",
  bakery: "Bakery", sweets: "Sweet shop", bar: "Bar", "food-court": "Food court", "cloud-kitchen": "Cloud kitchen", dhaba: "Dhaba", other: "Other" };
const kindName = (k: string) => KIND[k] ?? k.replace(/-/g, " ");
const safeUrl = (u: string) => /^https?:\/\//i.test(u) ? u : "";
const REASON: Record<string, string> = { unsubscribed: "Unsubscribed", bounced: "Bounced", complaint: "Complained", dnd: "DND (NCPR)", manual: "Do not contact" };
const EMAIL_STATUS: Record<string, string> = { valid: "Checked: mail server found", invalid: "Not a valid address", no_mail_server: "Domain takes no mail" };
const SORT_KEY: Record<string, string> = { Name: "name", Type: "kind", Stars: "stars", City: "city", Locality: "locality", Pincode: "pincode", "Cost for two": "cost_for_two" };
const EMAIL_RE = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g;

function saveFile(name: string, rows: string[][]) {
  const cell = (t: string) => { const s = /^[=+\-@\t\r]/.test(t) ? "'" + t : t; return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob(["﻿" + rows.map((r) => r.map(cell).join(",")).join("\r\n")], { type: "text/csv;charset=utf-8" }));
  link.download = name;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

/** Business Intelligence: administrators only (owner and system administrator). */
export function PlacesList() {
  const { user } = useSession();
  const [tab, setTab] = useState<Tab>("places");
  if (!user) return null;
  if (!hasPermission(user.permissions, "bi.access")) return <div className="mkd-page"><div className="page-heading"><div><p className="eyebrow">PLANNING &amp; ANALYTICS</p><h1>Places</h1>
    <p className="muted">Only administrators can open this page (Business Intelligence).</p></div></div></div>;
  return <div className="mkd-page">
    <div className="page-heading"><div><p className="eyebrow">PLANNING &amp; ANALYTICS</p><h1>Places</h1>
      <p className="muted">Restaurants, hotels, caterers, cafés and other food places, with phone, email and GPS where known. Every mailer and calling list leaves out the addresses on the do-not-contact list.</p></div></div>
    <WorkspaceTabs<Tab> label="Places sections" value={tab} onChange={setTab} items={[{ key: "places", label: "Places" }, { key: "blocks", label: "Do-not-contact list" }, { key: "check", label: "Check a mailing list" }]}>
      {tab === "places" ? <PlacesTab /> : tab === "blocks" ? <BlocksTab /> : <CheckTab />}
    </WorkspaceTabs>
  </div>;
}

// ---------------------------------------------------------------- places
function PlacesTab() {
  const [cities, setCities] = useState<Summary["outlets"]>([]);
  const [city, setCity] = useState("");
  const [kind, setKind] = useState("");
  const [contact, setContact] = useState("");
  const [stars, setStars] = useState("");
  const [deleted, setDeleted] = useState(false);
  const [notice, setNotice] = useState("");
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState<TableSort | null>(null);
  const [data, setData] = useState<Places | null>(null);
  const [loadedKey, setLoadedKey] = useState("");
  const [reload, setReload] = useState(0);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<{ mode: "view" | "edit" | "add"; id?: string } | null>(null);
  const [checking, setChecking] = useState<{ busy: boolean; message: string; failed?: boolean }>({ busy: false, message: "" });

  useEffect(() => {
    let live = true;
    api.request<Summary>("/market-data/summary").then((r) => { if (live) setCities([...r.outlets].sort((a, b) => a.city.localeCompare(b.city))); })
      .catch((e: Error) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, []);

  // Search after a short pause in typing, not on every key.
  useEffect(() => {
    const t = window.setTimeout(() => { setQ(typed.trim()); setPage(1); }, 350);
    return () => window.clearTimeout(t);
  }, [typed]);

  const params = new URLSearchParams({ page: String(page), size: String(PAGE) });
  if (city) params.set("city", city);
  if (kind) params.set("kind", kind);
  if (q) params.set("q", q);
  if (contact) params.set("contact", contact);
  if (stars) params.set("stars", stars);
  if (deleted) params.set("deleted", "true");
  const exportQuery = new URLSearchParams([...params].filter(([k]) => k !== "page" && k !== "size" && k !== "contact")).toString();
  if (sort && SORT_KEY[sort.column]) { params.set("sort", SORT_KEY[sort.column]); params.set("direction", sort.direction); }
  const key = `${params.toString()}#${reload}`;
  const loading = loadedKey !== key;
  useEffect(() => {
    let live = true;
    api.request<Places>(`/market-data/outlets?${key.split("#")[0]}`)
      .then((r) => { if (live) { setData(r); setError(""); } })
      .catch((e: Error) => { if (live) setError(e.message); })
      .finally(() => { if (live) setLoadedKey(key); });
    return () => { live = false; };
  }, [key]);

  async function checkEmails() {
    setChecking({ busy: true, message: "Checking email addresses: each domain is asked whether it takes mail. A city takes a minute or two…" });
    try {
      const r = await api.request<{ checked: number; valid: number; invalid: number; no_mail_server: number; not_answered: number; still_unchecked: number }>("/market-data/outlets/check-emails", "POST", { city });
      setChecking({ busy: false, message: `Checked ${n(r.checked)} places${city ? ` in ${city}` : ""}: ${n(r.valid)} have a working mail domain, ${n(r.no_mail_server)} use a domain that takes no mail and ${n(r.invalid)} are not valid addresses; those are left out of mailer lists.${r.not_answered ? ` ${n(r.not_answered)} domains did not answer in time and stay unchecked.` : ""}${r.still_unchecked ? ` ${n(r.still_unchecked)} addresses are still unchecked; run the check again.` : ""}` });
      setReload((v) => v + 1);
    } catch (err) { setChecking({ busy: false, failed: true, message: (err as Error).message }); }
  }

  // Places are never erased: Delete archives the place (kept in the change history) and Restore brings it back.
  async function remove(p: Place) {
    if (!window.confirm(`Delete ${p.name}? It is removed from the lists and downloads. You can restore it from "Show deleted places".`)) return;
    try { await api.request(`/market-data/outlets/${p.id}`, "DELETE"); setNotice(`${p.name} deleted.`); setReload((v) => v + 1); }
    catch (err) { setError((err as Error).message); }
  }
  async function restore(p: Place) {
    try { await api.request(`/market-data/outlets/${p.id}/restore`, "POST", {}); setNotice(`${p.name} restored.`); setReload((v) => v + 1); }
    catch (err) { setError((err as Error).message); }
  }

  const all = data ? data.kinds.reduce((s, k) => s + k.count, 0) : 0;
  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE)) : 1;
  const first = data && data.total ? (page - 1) * PAGE + 1 : 0;
  const last = data ? Math.min(page * PAGE, data.total) : 0;
  const download = (purpose: string) => `/api/market-data/outlets/export.csv?${[exportQuery, purpose ? `purpose=${purpose}` : contact ? `contact=${contact}` : ""].filter(Boolean).join("&")}`;

  return <section className="panel mkd-card">
    <div className="pl-filters">
      <label>City<select value={city} onChange={(e) => { setCity(e.target.value); setKind(""); setPage(1); }}>
        <option value="">All cities</option>
        {cities.map((c) => <option key={c.city} value={c.city}>{c.city} ({n(c.count)})</option>)}
      </select></label>
      <label>Contact details<select value={contact} onChange={(e) => { setContact(e.target.value); setPage(1); }}>
        <option value="">Any</option><option value="any">Has phone or email</option><option value="phone">Has phone</option><option value="email">Has email</option>
        <option value="mailable">Email that can be mailed</option>
      </select></label>
      <label>Star class<select value={stars} onChange={(e) => { setStars(e.target.value); setPage(1); }}>
        <option value="">Any</option><option value="5">5-star</option><option value="4">4-star</option><option value="3">3-star</option>
        <option value="3+">3-star and above</option><option value="classified">Any official classification</option><option value="registered">Registered with Ministry of Tourism, not classified</option>
      </select></label>
      <label className="pl-search">Search<span><Search aria-hidden="true" /><input type="search" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="Name, area, cuisine or 6-digit pincode" /></span></label>
      <label className="pl-deleted-toggle"><input type="checkbox" checked={deleted} onChange={(e) => { setDeleted(e.target.checked); setPage(1); setNotice(""); }} />Show deleted places</label>
      <button type="button" className="button-primary pl-add" onClick={() => setOpen({ mode: "add" })}><Plus aria-hidden="true" />Add place</button>
    </div>
    <div className="pl-actions">
      <a className="button-secondary" href={download("")} download aria-disabled={!data?.total} title="The places matching these filters (up to 2 lakh rows) with phone, email, GPS and source. Addresses on the do-not-contact list are left out.">
        <Download aria-hidden="true" />Download CSV</a>
      <a className="button-secondary" href={download("mailer")} download aria-disabled={!data?.total} title="One row per place with an email that may be mailed, and a personal unsubscribe link to put at the foot of each mail.">
        <Mail aria-hidden="true" />Mailer list</a>
      <a className="button-secondary" href={download("calling")} download aria-disabled={!data?.total} title="Places with a phone number, leaving out numbers on the do-not-contact list (including DND).">
        <Phone aria-hidden="true" />Calling list</a>
      <button type="button" className="button-secondary" disabled={checking.busy} onClick={() => void checkEmails()}><MailCheck aria-hidden="true" />{checking.busy ? "Checking…" : `Check emails${city ? ` in ${city}` : ""}`}</button>
    </div>
    {checking.message && <p role={checking.failed ? "alert" : "status"} className={checking.failed ? "error-message" : "mkd-note"}>{checking.message}</p>}
    {data && <div className="tp-kinds" role="group" aria-label="Type of place">
      <button type="button" aria-pressed={!kind} onClick={() => { setKind(""); setPage(1); }}>All {n(all)}</button>
      {data.kinds.map((k) => <button key={k.kind} type="button" aria-pressed={kind === k.kind} onClick={() => { setKind(k.kind); setPage(1); }}>{kindName(k.kind)} {n(k.count)}</button>)}
    </div>}
    {error && <p role="alert" className="error-message">{error}</p>}
    {notice && <p role="status" className="mkd-note">{notice}</p>}
    {deleted && <p className="mkd-note">Showing deleted places. Restore puts a place back in the lists; its change history shows who deleted it and when.</p>}
    <DataTable label="Places" pageSize={PAGE} sort={sort} onSort={(s) => { setSort(s); setPage(1); }}>
      <thead><tr><th>Name</th><th>Type</th><th>Stars</th><th data-sort="off">Contact</th><th>City</th><th>Locality</th><th>Pincode</th><th data-sort="off">Cuisines</th><th className="num">Cost for two</th><th data-sort="off">Source</th><th data-sort="off" aria-label="Actions"></th></tr></thead>
      <tbody>{(data?.items ?? []).map((p) => <tr key={p.id}>
        <td><strong>{p.name}</strong>{p.address && <small className="tp-address">{p.address}</small>}</td>
        <td>{ONE[p.kind] ?? kindName(p.kind)}</td>
        <td>{p.star_class || "—"}</td>
        <td className="pl-contact"><Contacts place={p} /></td>
        <td>{p.city}</td><td>{p.locality || "—"}</td><td>{p.pincode || "—"}</td><td>{p.cuisines.replace(/,/g, ", ") || "—"}</td>
        <td className="num">{p.cost_for_two ? `₹${n(p.cost_for_two)}` : "—"}</td>
        <td>{safeUrl(p.url) ? <a href={safeUrl(p.url)} target="_blank" rel="noopener noreferrer" className="pl-source">{p.source}<ExternalLink aria-hidden="true" className="tp-link" /></a> : p.source}</td>
        <td className="pl-row-actions">
          <button type="button" className="pl-icon" aria-label={`View ${p.name}`} title="View" onClick={() => setOpen({ mode: "view", id: p.id })}><Eye aria-hidden="true" /></button>
          {deleted ? <button type="button" className="pl-icon" aria-label={`Restore ${p.name}`} title="Restore" onClick={() => void restore(p)}><RotateCcw aria-hidden="true" /></button>
            : <><button type="button" className="pl-icon" aria-label={`Edit ${p.name}`} title="Edit" onClick={() => setOpen({ mode: "edit", id: p.id })}><Pencil aria-hidden="true" /></button>
              <button type="button" className="pl-icon pl-icon-danger" aria-label={`Delete ${p.name}`} title="Delete" onClick={() => void remove(p)}><Trash2 aria-hidden="true" /></button></>}
        </td>
      </tr>)}</tbody></DataTable>
    <nav className="tp-pager" aria-label="Places pages">
      <span>{loading ? "Loading…" : data?.total ? `${n(first)}–${n(last)} of ${n(data.total)}` : <><Store aria-hidden="true" className="tp-link" /> No places match.</>}</span>
      <button type="button" className="button-secondary" disabled={page <= 1 || loading} onClick={() => setPage(1)}>First</button>
      <button type="button" className="button-secondary" disabled={page <= 1 || loading} onClick={() => setPage(page - 1)}>Previous</button>
      <span className="pl-page">Page {n(page)} of {n(pages)}</span>
      <button type="button" className="button-secondary" disabled={page >= pages || loading} onClick={() => setPage(page + 1)}>Next</button>
      <button type="button" className="button-secondary" disabled={page >= pages || loading} onClick={() => setPage(pages)}>Last</button>
    </nav>
    <p className="muted pl-credit">Sources: restaurant listings from <a href="https://indiarestros.com" target="_blank" rel="noopener noreferrer">IndiaRestros (indiarestros.com)</a>;
      hotels, caterers, contact details and places in other cities from <a href="https://overturemaps.org" target="_blank" rel="noopener noreferrer">Overture Maps Foundation</a> (CDLA Permissive 2.0, includes OpenStreetMap data © OpenStreetMap contributors).
      Overture&apos;s hotels include lodges, guest houses and homestays.</p>
    {open && <PlaceDialog key={`${open.mode}-${open.id ?? "new"}`} mode={open.mode} id={open.id} onMode={(mode) => setOpen({ ...open, mode })}
      onClose={() => setOpen(null)} onSaved={(id) => { setOpen({ mode: "view", id }); setReload((v) => v + 1); }} />}
  </section>;
}

function Contacts({ place }: { place: Place }) {
  const phones = place.phone ? place.phone.split(", ") : [];
  const emails = place.email ? place.email.split(", ") : [];
  if (!phones.length && !emails.length && !safeUrl(place.website)) return <>—</>;
  const bad = place.email_status === "invalid" || place.email_status === "no_mail_server";
  return <>
    {phones.map((t) => place.blocked?.[t] ? <span key={t} className="pl-blocked" title={REASON[place.blocked[t]]}><Ban aria-hidden="true" />{t}</span>
      : <a key={t} href={`tel:${t.replace(/\s/g, "")}`}><Phone aria-hidden="true" />{t}</a>)}
    {emails.map((e) => place.blocked?.[e] ? <span key={e} className="pl-blocked" title={REASON[place.blocked[e]]}><Ban aria-hidden="true" />{e}</span>
      : <a key={e} href={`mailto:${e}`} className={bad ? "pl-bad" : undefined} title={EMAIL_STATUS[place.email_status]}><Mail aria-hidden="true" />{e}</a>)}
    {safeUrl(place.website) && <a href={safeUrl(place.website)} target="_blank" rel="noopener noreferrer"><ExternalLink aria-hidden="true" />Website</a>}
  </>;
}

type Draft = Record<"name" | "kind" | "cuisines" | "diet" | "locality" | "city" | "state" | "pincode" | "address" | "latitude" | "longitude" | "hours" | "cost_for_two" | "price_band" | "phone" | "email" | "website", string>;
const EMPTY: Draft = { name: "", kind: "restaurant", cuisines: "", diet: "", locality: "", city: "", state: "", pincode: "", address: "", latitude: "", longitude: "", hours: "",
  cost_for_two: "", price_band: "", phone: "", email: "", website: "" };
const toDraft = (p: PlaceFull): Draft => Object.fromEntries(Object.keys(EMPTY).map((k) => [k, p[k as keyof PlaceFull] == null ? "" : String(p[k as keyof PlaceFull])])) as Draft;

function PlaceDialog({ mode, id, onMode, onClose, onSaved }: { mode: "view" | "edit" | "add"; id?: string; onMode: (m: "view" | "edit") => void; onClose: () => void; onSaved: (id: string) => void }) {
  const [place, setPlace] = useState<PlaceFull | null>(null);
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");

  useEffect(() => {
    if (!id) return;
    let live = true;
    api.request<PlaceFull>(`/market-data/outlets/${id}`).then((p) => { if (live) { setPlace(p); setDraft(toDraft(p)); } }).catch((e: Error) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [id]);

  const set = (k: keyof Draft) => (e: ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setDraft((d) => ({ ...d, [k]: e.target.value }));
  const num = (v: string) => v.trim() === "" ? null : Number(v);

  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true); setError("");
    const body = { ...draft, latitude: num(draft.latitude), longitude: num(draft.longitude), cost_for_two: num(draft.cost_for_two), price_band: num(draft.price_band) };
    try {
      const saved = await api.request<PlaceFull>(mode === "add" ? "/market-data/outlets" : `/market-data/outlets/${id}`, mode === "add" ? "POST" : "PUT", body);
      onSaved(saved.id);
    } catch (err) { setError((err as Error).message); setBusy(false); }
  }

  async function blockValue(value: string) {
    setNote("");
    try {
      await api.request("/market-data/contact-blocks", "POST", { values: [value], reason: "manual", note: place ? `From ${place.name}` : "" });
      const p = await api.request<PlaceFull>(`/market-data/outlets/${id}`);
      setPlace(p); setNote(`${value} is now on the do-not-contact list.`);
    } catch (err) { setError((err as Error).message); }
  }

  if (mode === "view") {
    const p = place;
    return <RecordDialog title={p ? p.name : "Place"} onClose={onClose} feedback={error ? <p role="alert" className="error-message">{error}</p> : note ? <p role="status" className="mkd-note">{note}</p> : null}>
      {!p ? <p className="muted">Loading…</p> : <div className="pl-view">
        <dl className="pl-dl">
          <div><dt>Type</dt><dd>{ONE[p.kind] ?? kindName(p.kind)}</dd></div>
          <div><dt>Cuisines</dt><dd>{p.cuisines.replace(/,/g, ", ") || "—"}</dd></div>
          <div className="pl-wide"><dt>Address</dt><dd>{p.address || "—"}</dd></div>
          <div><dt>Locality</dt><dd>{p.locality || "—"}</dd></div>
          <div><dt>City</dt><dd>{p.city || "—"}</dd></div>
          <div><dt>State</dt><dd>{p.state || "—"}</dd></div>
          <div><dt>Pincode</dt><dd>{p.pincode ? `${p.pincode}${p.pincode_source === "nearby" ? ` (from nearby places, ${p.pincode_confidence}% agree)` : p.pincode_source === "address" ? " (from the address)" : ""}` : "—"}</dd></div>
          <div><dt>GPS</dt><dd>{p.latitude != null && p.longitude != null ? <a href={`https://www.openstreetmap.org/?mlat=${p.latitude}&mlon=${p.longitude}#map=18/${p.latitude}/${p.longitude}`} target="_blank" rel="noopener noreferrer">{p.latitude.toFixed(6)}, {p.longitude.toFixed(6)}</a> : "—"}</dd></div>
          <div><dt>Hours</dt><dd>{p.hours || "—"}</dd></div>
          <div><dt>Cost for two</dt><dd>{p.cost_for_two ? `₹${n(p.cost_for_two)}` : "—"}</dd></div>
          <div><dt>Diet</dt><dd>{p.diet || "—"}</dd></div>
        </dl>
        <h3 className="pl-sub">Contact</h3>
        <ul className="pl-contact-list">
          {[...(p.phone ? p.phone.split(", ").map((v) => ({ v, kind: "phone" })) : []), ...(p.email ? p.email.split(", ").map((v) => ({ v, kind: "email" })) : [])].map(({ v, kind }) =>
            <li key={v}>{kind === "phone" ? <Phone aria-hidden="true" /> : <Mail aria-hidden="true" />}
              {p.blocked[v] ? <span className="pl-blocked"><Ban aria-hidden="true" />{v} · {REASON[p.blocked[v]]}</span> : <a href={kind === "phone" ? `tel:${v.replace(/\s/g, "")}` : `mailto:${v}`}>{v}</a>}
              {kind === "email" && !p.blocked[v] && p.email_status && <small className={p.email_status === "valid" ? "muted" : "pl-bad"}>{EMAIL_STATUS[p.email_status]}</small>}
              {!p.blocked[v] && <button type="button" className="button-text pl-block-btn" onClick={() => void blockValue(v)}><Ban aria-hidden="true" />Do not contact</button>}
            </li>)}
          {safeUrl(p.website) && <li><ExternalLink aria-hidden="true" /><a href={safeUrl(p.website)} target="_blank" rel="noopener noreferrer">{p.website}</a></li>}
          {!p.phone && !p.email && !safeUrl(p.website) && <li className="muted">No contact details yet. Use Edit to add them.</li>}
        </ul>
        {p.menu_items && <><h3 className="pl-sub">Menu items</h3><p className="pl-menu">{p.menu_items}</p></>}
        <p className="muted pl-meta">Source: {safeUrl(p.url) ? <a href={safeUrl(p.url)} target="_blank" rel="noopener noreferrer">{p.source}</a> : p.source} ({p.source_id}){p.edited ? " · edited by hand, so later uploads leave it unchanged" : ""}{p.contacts_from ? ` · ${p.contacts_from.replace("website:", "read from its website:")}` : ""} · updated {new Date(p.updated_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}</p>
        {p.is_active ? <div className="pl-dialog-actions"><button type="button" className="button-primary" onClick={() => onMode("edit")}><Pencil aria-hidden="true" />Edit</button></div>
          : <p className="mkd-note">This place is deleted. Restore it from the list (Show deleted places) to edit it.</p>}
        <RecordHistory entityType="market_outlets" entityId={p.id} />
      </div>}
    </RecordDialog>;
  }

  const ready = mode === "add" || !!place;
  return <FormDialog title={mode === "add" ? "Add place" : `Edit ${place?.name ?? "place"}`} onClose={onClose} onSubmit={(e) => void save(e)} busy={busy} canSubmit={ready}
    submitLabel={mode === "add" ? "Add place" : "Save"} feedback={error ? <p role="alert" className="error-message">{error}</p> : null}>
    {!ready ? <p className="muted">Loading…</p> : <>
      <FormRow><FormField label="Name" required><input value={draft.name} onChange={set("name")} required maxLength={250} /></FormField>
        <FormField label="Type"><select value={draft.kind} onChange={set("kind")}>{Object.entries(ONE).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></FormField></FormRow>
      <FormField label="Address"><textarea value={draft.address} onChange={set("address")} rows={2} maxLength={2000} /></FormField>
      <FormRow><FormField label="Locality"><input value={draft.locality} onChange={set("locality")} maxLength={150} /></FormField>
        <FormField label="City" required><input value={draft.city} onChange={set("city")} required maxLength={100} /></FormField></FormRow>
      <FormRow><FormField label="State"><input value={draft.state} onChange={set("state")} maxLength={100} /></FormField>
        <FormField label="Pincode"><input value={draft.pincode} onChange={set("pincode")} inputMode="numeric" pattern="[1-9][0-9]{5}" maxLength={6} /></FormField></FormRow>
      <FormRow><FormField label="Latitude"><input value={draft.latitude} onChange={set("latitude")} inputMode="decimal" type="number" step="any" min={-90} max={90} /></FormField>
        <FormField label="Longitude"><input value={draft.longitude} onChange={set("longitude")} inputMode="decimal" type="number" step="any" min={-180} max={180} /></FormField></FormRow>
      <FormRow><FormField label="Phone numbers (comma separated)"><input value={draft.phone} onChange={set("phone")} maxLength={200} placeholder="+91 98765 43210" /></FormField>
        <FormField label="Email addresses (comma separated)"><input value={draft.email} onChange={set("email")} maxLength={300} placeholder="owner@example.com" /></FormField></FormRow>
      <FormField label="Website"><input value={draft.website} onChange={set("website")} type="url" maxLength={500} placeholder="https://" /></FormField>
      <FormRow><FormField label="Cuisines"><input value={draft.cuisines} onChange={set("cuisines")} maxLength={2000} /></FormField>
        <FormField label="Diet"><input value={draft.diet} onChange={set("diet")} maxLength={100} placeholder="veg, non-veg" /></FormField></FormRow>
      <FormRow><FormField label="Hours"><input value={draft.hours} onChange={set("hours")} maxLength={300} placeholder="Mo-Su 11:00-23:00" /></FormField>
        <FormField label="Cost for two (₹)"><input value={draft.cost_for_two} onChange={set("cost_for_two")} type="number" min={0} step={1} /></FormField></FormRow>
      {mode === "edit" && <p className="muted pl-meta">Saved changes are kept even when the source file is uploaded again.</p>}
    </>}
  </FormDialog>;
}

// ---------------------------------------------------------------- do-not-contact list
function BlocksTab() {
  const [data, setData] = useState<Blocks | null>(null);
  const [channel, setChannel] = useState("");
  const [reason, setReason] = useState("");
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [reload, setReload] = useState(0);
  const [error, setError] = useState("");
  const [values, setValues] = useState("");
  const [addReason, setAddReason] = useState("manual");
  const [addNote, setAddNote] = useState("");
  const [message, setMessage] = useState<{ text: string; failed?: boolean } | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const t = window.setTimeout(() => { setQ(typed.trim()); setPage(1); }, 350);
    return () => window.clearTimeout(t);
  }, [typed]);
  const query = new URLSearchParams({ page: String(page) });
  if (channel) query.set("channel", channel);
  if (reason) query.set("reason", reason);
  if (q) query.set("q", q);
  const key = `${query.toString()}#${reload}`;
  useEffect(() => {
    let live = true;
    api.request<Blocks>(`/market-data/contact-blocks?${key.split("#")[0]}`).then((r) => { if (live) { setData(r); setError(""); } }).catch((e: Error) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [key]);

  const told = (r: { added: number; already_listed: number; invalid_count: number }) =>
    `Added ${n(r.added)}${r.already_listed ? `; ${n(r.already_listed)} were already on the list` : ""}${r.invalid_count ? `; ${n(r.invalid_count)} entries were not an email address or a 10-digit phone number` : ""}.`;

  async function add(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const list = values.split(/[\n,;]+/).map((v) => v.trim()).filter(Boolean);
    if (!list.length) return;
    setBusy(true); setMessage(null);
    try {
      const r = await api.request<{ added: number; already_listed: number; invalid_count: number }>("/market-data/contact-blocks", "POST", { values: list.slice(0, 5000), reason: addReason, note: addNote });
      setMessage({ text: told(r) }); setValues(""); setAddNote(""); setReload((v) => v + 1);
    } catch (err) { setMessage({ text: (err as Error).message, failed: true }); }
    setBusy(false);
  }

  async function upload(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]; e.target.value = "";
    if (!file) return;
    setBusy(true); setMessage(null);
    const form = new FormData(); form.append("file", file); form.append("reason", addReason); form.append("note", addNote || file.name);
    try {
      const r = await api.request<{ added: number; already_listed: number; invalid_count: number }>("/market-data/contact-blocks/import", "POST", form);
      setMessage({ text: `${file.name}: ${told(r)}` }); setReload((v) => v + 1);
    } catch (err) { setMessage({ text: (err as Error).message, failed: true }); }
    setBusy(false);
  }

  async function remove(b: Block) {
    if (!window.confirm(`Take ${b.value} off the do-not-contact list? It will be included in mailers and calling lists again.`)) return;
    try { await api.request(`/market-data/contact-blocks/${b.id}`, "DELETE"); setReload((v) => v + 1); }
    catch (err) { setMessage({ text: (err as Error).message, failed: true }); }
  }

  const pages = data ? Math.max(1, Math.ceil(data.total / 50)) : 1;
  return <section className="panel mkd-card">
    <p className="muted">India has no national do-not-email register, so this list is ours: unsubscribes from mailer links arrive here by themselves; add bounces and complaints from your mail tool by uploading its export.
      For phones, the DND register (NCPR) can only be checked by a DLT-registered telemarketer: upload the numbers their scrub marks as DND with the reason “DND (NCPR)”.</p>
    {data && <div className="tp-kinds" role="group" aria-label="Reason">
      <button type="button" aria-pressed={!reason} onClick={() => { setReason(""); setPage(1); }}>All {n(Object.values(data.counts).reduce((a, b) => a + b, 0))}</button>
      {Object.entries(REASON).map(([k, v]) => <button key={k} type="button" aria-pressed={reason === k} onClick={() => { setReason(k); setPage(1); }}>{v} {n(data.counts[k])}</button>)}
    </div>}
    <form className="pl-block-form" onSubmit={(e) => void add(e)}>
      <label className="pl-wide">Emails or phone numbers (one per line, or separated by commas)<textarea value={values} onChange={(e) => setValues(e.target.value)} rows={3} placeholder={"owner@example.com\n98765 43210"} /></label>
      <label>Reason<select value={addReason} onChange={(e) => setAddReason(e.target.value)}>{Object.entries(REASON).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
      <label>Note<input value={addNote} onChange={(e) => setAddNote(e.target.value)} maxLength={300} placeholder="Optional" /></label>
      <div className="pl-block-buttons">
        <button type="submit" className="button-primary" disabled={busy || !values.trim()}><Ban aria-hidden="true" />Add to list</button>
        <label className="button-secondary pl-file"><Upload aria-hidden="true" />Upload CSV or text file<input type="file" accept=".csv,.txt,text/csv,text/plain" onChange={(e) => void upload(e)} disabled={busy} /></label>
      </div>
    </form>
    {message && <p role={message.failed ? "alert" : "status"} className={message.failed ? "error-message" : "mkd-note"}>{message.text}</p>}
    <div className="pl-filters">
      <label>Kind<select value={channel} onChange={(e) => { setChannel(e.target.value); setPage(1); }}><option value="">Emails and phones</option><option value="email">Emails</option><option value="phone">Phones</option></select></label>
      <label className="pl-search">Search<span><Search aria-hidden="true" /><input type="search" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="Email or phone number" /></span></label>
    </div>
    {error && <p role="alert" className="error-message">{error}</p>}
    <DataTable label="Do-not-contact list" pageSize={50}><thead><tr><th>Email or phone</th><th>Reason</th><th>Note</th><th>Added by</th><th>Added</th><th data-sort="off" aria-label="Actions"></th></tr></thead>
      <tbody>{(data?.items ?? []).map((b) => <tr key={b.id}><td>{b.channel === "phone" ? <Phone aria-hidden="true" className="tp-link" /> : <Mail aria-hidden="true" className="tp-link" />} {b.value}</td>
        <td>{REASON[b.reason] ?? b.reason}</td><td>{b.note || "—"}</td><td>{b.source === "unsubscribe link" ? "Unsubscribe link" : b.source === "import" ? "File upload" : "This page"}</td>
        <td>{new Date(b.created_at).toLocaleDateString("en-IN", { dateStyle: "medium" })}</td>
        <td className="pl-row-actions"><button type="button" className="pl-icon" aria-label={`Remove ${b.value}`} title="Remove from the list" onClick={() => void remove(b)}><Trash2 aria-hidden="true" /></button></td></tr>)}</tbody></DataTable>
    {data && data.total > 50 && <nav className="tp-pager" aria-label="List pages"><span>{n(data.total)} entries</span>
      <button type="button" className="button-secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
      <span className="pl-page">Page {n(page)} of {n(pages)}</span>
      <button type="button" className="button-secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button></nav>}
    {data && !data.total && <p className="muted">The list is empty.</p>}
  </section>;
}

// ---------------------------------------------------------------- check a mailing list
type CheckRow = { email: string; status: string };
const STATUS_NAME: Record<string, string> = { ok: "OK to mail", duplicate: "Repeat", invalid: "Not an email address", no_mail_server: "Domain takes no mail", unchecked: "Domain did not answer (left out)", ...REASON };

function CheckTab() {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<{ name: string; items: CheckRow[] } | null>(null);

  async function run(source: string, name: string) {
    const emails = source.match(EMAIL_RE) ?? [];
    if (!emails.length) { setError("No email addresses found."); return; }
    setBusy(true); setError(""); setResult(null);
    try {
      const items: CheckRow[] = [];
      for (let at = 0; at < emails.length; at += 50000) {
        const r = await api.request<{ items: CheckRow[] }>("/market-data/contact-blocks/check-list", "POST", { emails: emails.slice(at, at + 50000) });
        items.push(...r.items);
      }
      setResult({ name, items });
    } catch (err) { setError((err as Error).message); }
    setBusy(false);
  }

  async function upload(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]; e.target.value = "";
    if (!file) return;
    if (file.size > 20 * 1024 * 1024) { setError("Use a file of 20 MB or less."); return; }
    await run(await file.text(), file.name.replace(/\.[^.]+$/, ""));
  }

  const counts: Record<string, number> = {};
  for (const r of result?.items ?? []) counts[r.status] = (counts[r.status] ?? 0) + 1;
  const ok = (result?.items ?? []).filter((r) => r.status === "ok");
  const left = (result?.items ?? []).filter((r) => r.status !== "ok");
  return <section className="panel mkd-card">
    <p className="muted">Run every mailing list through this check before it is sent, wherever the list came from. Each address is checked against the do-not-contact list
      (unsubscribed, bounced, complained, blocked), must be a real address, and its domain must take mail. Repeats are dropped. Download the cleaned list and send to that only.</p>
    <div className="pl-check">
      <label className="pl-wide">Paste addresses<textarea value={text} onChange={(e) => setText(e.target.value)} rows={5} placeholder="Paste a column of emails, or any text that contains them" /></label>
      <div className="pl-block-buttons">
        <button type="button" className="button-primary" disabled={busy || !text.trim()} onClick={() => void run(text, "pasted-list")}><ShieldCheck aria-hidden="true" />{busy ? "Checking…" : "Check"}</button>
        <label className="button-secondary pl-file"><Upload aria-hidden="true" />Check a CSV or text file<input type="file" accept=".csv,.txt,text/csv,text/plain" onChange={(e) => void upload(e)} disabled={busy} /></label>
      </div>
    </div>
    {error && <p role="alert" className="error-message">{error}</p>}
    {result && <>
      <div className="mkd-note" role="status"><strong>{n(ok.length)} of {n(result.items.length)} addresses can be mailed.</strong>{" "}
        {Object.entries(counts).filter(([k]) => k !== "ok").map(([k, v]) => `${STATUS_NAME[k] ?? k}: ${n(v)}`).join(" · ")}</div>
      <div className="pl-actions">
        <button type="button" className="button-primary" disabled={!ok.length} onClick={() => saveFile(`${result.name}-ok-to-mail.csv`, [["email"], ...ok.map((r) => [r.email])])}><Download aria-hidden="true" />Download the {n(ok.length)} to mail</button>
        <button type="button" className="button-secondary" onClick={() => saveFile(`${result.name}-check-report.csv`, [["email", "result"], ...result.items.map((r) => [r.email, STATUS_NAME[r.status] ?? r.status])])}><Download aria-hidden="true" />Full report</button>
      </div>
      {left.length > 0 && <DataTable label="Left out" pageSize={20}><thead><tr><th>Email</th><th>Why it is left out</th></tr></thead>
        <tbody>{left.slice(0, 2000).map((r, i) => <tr key={`${r.email}-${i}`}><td>{r.email}</td><td>{STATUS_NAME[r.status] ?? r.status}</td></tr>)}</tbody></DataTable>}
    </>}
  </section>;
}
