"use client";
/* RECLAIM › Setup (staff): open or close the marketplace, commission and time limits, the pilot services and the cities served. */
import {useCallback, useEffect, useState, type FormEvent} from "react";
import {ArrowLeft, MapPin, Pencil, Plus, ShieldCheck} from "lucide-react";
import {api} from "@/lib/api";
import {ErrorMessage} from "@/components/masters/master-workspace";
import "./reclaim.css";

type Settings = {is_open: boolean; commission_percent: string; review_days: number; reminder_days: number[]; provider_response_hours: number; auto_approve: boolean; subscription_fee: string; version: number};
type Service = {id: string; code: string; name: string; description: string; rules: string[]; category: string; model: "commission" | "subscription"; is_active: boolean; version: number};
type City = {id: string; name: string; state: string; aliases: string[]; latitude: string; longitude: string; is_active: boolean; version: number; nearest: {name: string; km: number}[]};
type Offer = {id: string; name: string; free_months: number; max_providers: number | null; starts_on: string; ends_on: string | null; is_active: boolean; version: number; used: number};
type Setup = {offers: Offer[]; settings: Settings; services: Service[]; cities: City[]; can_manage: boolean; categories: Record<string, string>; models: Record<string, string>};
type Save = (path: string, method: "PUT" | "POST", body: unknown, done: string) => Promise<boolean>;
const TABS = [["settings", "Settings"], ["services", "Services"], ["offers", "Offers"], ["cities", "Cities"]] as const;

export function ReclaimSetup() {
  const [data, setData] = useState<Setup | null>(null); const [tab, setTab] = useState<(typeof TABS)[number][0]>("settings");
  const [error, setError] = useState<unknown>(null); const [notice, setNotice] = useState(""); const [busy, setBusy] = useState(false);
  const load = useCallback(() => api.request<Setup>("/reclaim/admin/setup").then(setData).catch(setError), []);
  useEffect(() => { void load(); }, [load]);
  const save: Save = async (path, method, body, done) => {
    setBusy(true); setError(null); setNotice("");
    try { await api.request(`/reclaim/admin/${path}`, method, body); await load(); setNotice(done); return true; }
    catch (e) { setError(e); return false; } finally { setBusy(false); }
  };
  const shared = {busy, save, canManage: !!data?.can_manage};
  return <div className="rcl">
    <div className="page-heading"><div><p className="eyebrow">RECLAIM</p><h1>Setup</h1><p className="muted">RECLAIM connects people and businesses with checked providers: temple services and rites, family care, and business help. Set what it offers, where, and on what terms.</p></div>
      {data && <span className={`rcl-pill ${data.settings.is_open ? "is-on" : ""}`}>{data.settings.is_open ? "Open" : "Closed"}</span>}</div>
    <div className="rcl-tabs" role="tablist" aria-label="RECLAIM setup">{TABS.map(([key, label]) => <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => { setTab(key); setError(null); setNotice(""); }}>{label}</button>)}</div>
    <ErrorMessage error={error}/>{notice && <p role="status" className="success-notice">{notice}</p>}
    {!data && !error ? <p className="muted">Loading RECLAIM setup…</p> : null}
    {data && !data.can_manage && <p className="rcl-note">You can view this setup. A RECLAIM Manager can change it.</p>}
    {data && tab === "settings" && <SettingsForm key={data.settings.version} value={data.settings} {...shared}/>}
    {data && tab === "services" && <Services data={data} {...shared}/>}
    {data && tab === "offers" && <Offers rows={data.offers} {...shared}/>}
    {data && tab === "cities" && <Cities rows={data.cities} {...shared}/>}
  </div>;
}

type Shared = {busy: boolean; save: Save; canManage: boolean};

function SettingsForm({value, busy, save, canManage}: Shared & {value: Settings}) {
  const [v, setV] = useState({...value, reminder_days: value.reminder_days.join(", ")});
  const submit = (e: FormEvent) => { e.preventDefault(); void save("settings", "PUT", {...v, reminder_days: v.reminder_days.split(",").map(x => x.trim()).filter(Boolean).map(Number)}, "Settings saved."); };
  return <form className="rcl-card" onSubmit={submit}><fieldset disabled={busy || !canManage}>
    <label className="rcl-check"><input type="checkbox" checked={v.is_open} onChange={e => setV({...v, is_open: e.target.checked})}/><span><strong>RECLAIM is open</strong><small>When closed, no one can register or post a new request. Work already agreed continues. Keep it closed until registration is ready.</small></span></label>
    <label className="rcl-check"><input type="checkbox" checked={v.auto_approve} onChange={e => setV({...v, auto_approve: e.target.checked})}/><span><strong>Approve business providers automatically when the GST check passes</strong><small>The GSTIN must be active on the GST register and the legal name must match. People who apply, and anything flagged, wait for a reviewer. Needs Cashfree set up on the server.</small></span></label>
    <div className="rcl-fields">
      <label>Commission (%)<input type="number" min={0} max={50} step="0.01" required value={v.commission_percent} onChange={e => setV({...v, commission_percent: e.target.value})}/><small>Taken from the provider&apos;s payout. Each agreement keeps the rate it was awarded at.</small></label>
      <label>Provider subscription (₹ a month)<input type="number" min={0} max={100000} step="1" required value={v.subscription_fee} onChange={e => setV({...v, subscription_fee: e.target.value})}/><small>For providers of subscription services such as poojas and rites. Requesters never pay to post.</small></label>
      <label>Provider must respond within (hours)<input type="number" min={1} max={168} required value={v.provider_response_hours} onChange={e => setV({...v, provider_response_hours: Number(e.target.value)})}/><small>While nobody responds, each further period shows the request in the next nearest city.</small></label>
      <label>Requester reviews work within (days)<input type="number" min={2} max={30} required value={v.review_days} onChange={e => setV({...v, review_days: Number(e.target.value)})}/><small>After this a RECLAIM Manager decides. Money is never released automatically.</small></label>
      <label>Remind the requester on days<input required pattern="\s*\d+\s*(,\s*\d+\s*)*" value={v.reminder_days} onChange={e => setV({...v, reminder_days: e.target.value})}/><small>Separate days with commas, for example 3, 6.</small></label>
    </div>
    {canManage && <div className="form-actions"><button className="button-primary">{busy ? "Saving…" : "Save settings"}</button></div>}
  </fieldset></form>;
}

type ServiceForm = {name: string; description: string; rules: string; category: string; model: "commission" | "subscription"; is_active: boolean};

function Services({data, busy, save, canManage}: Shared & {data: Setup}) {
  const [adding, setAdding] = useState(false);
  const groups = Object.entries(data.categories).map(([key, label]) => [key, label, data.services.filter(s => s.category === key)] as const).filter(([, , list]) => list.length);
  if (adding) return <ServiceEditor title="Add a service" data={data} busy={busy} value={{name: "", description: "", rules: "", category: "temple", model: "subscription", is_active: true}}
    onCancel={() => setAdding(false)} onSave={v => save("services", "POST", {...v, rules: v.rules.split("\n")}, `${v.name} added.`).then(ok => { if (ok) setAdding(false); })}/>;
  return <div className="rcl-stack">
    {canManage && <div><button type="button" className="button-primary" onClick={() => setAdding(true)}><Plus aria-hidden="true"/>Add service</button></div>}
    {groups.map(([key, label, list]) => <section key={key} className="rcl-group"><h2>{label} <span className="rcl-count">{list.filter(s => s.is_active).length} of {list.length} offered</span></h2>
      <div className="rcl-grid">{list.map(s => <ServiceCard key={`${s.id}:${s.version}`} value={s} data={data} busy={busy} save={save} canManage={canManage}/>)}</div></section>)}
  </div>;
}

function ServiceCard({value, data, busy, save, canManage}: Shared & {value: Service; data: Setup}) {
  const [editing, setEditing] = useState(false);
  if (editing) return <ServiceEditor title={`Edit ${value.name}`} data={data} busy={busy} value={{...value, rules: value.rules.join("\n")}} onCancel={() => setEditing(false)}
    onSave={v => save(`services/${value.id}`, "PUT", {...v, rules: v.rules.split("\n"), version: value.version}, `${v.name} saved.`).then(ok => { if (ok) setEditing(false); })}/>;
  return <article className="rcl-card"><header><h3>{value.name}</h3><span className={`rcl-pill ${value.is_active ? "is-on" : ""}`}>{value.is_active ? "Offered" : "Off"}</span></header>
    <p>{value.description}</p><p className="muted">{value.model === "subscription" ? "Provider subscription; paid through RECLAIM without commission." : "Paid through RECLAIM, with commission."}</p>
    <details><summary><ShieldCheck aria-hidden="true"/>Safety rules</summary><ul>{value.rules.map(r => <li key={r}>{r}</li>)}</ul></details>
    {canManage && <div><button type="button" className="button-secondary" onClick={() => setEditing(true)}><Pencil aria-hidden="true"/>Edit {value.name}</button></div>}</article>;
}

function ServiceEditor({title, value, data, busy, onSave, onCancel}: {title: string; value: ServiceForm; data: Setup; busy: boolean; onSave: (v: ServiceForm) => void; onCancel: () => void}) {
  const [v, setV] = useState(value);
  const fields = ({name, description, rules, category, model, is_active}: ServiceForm): ServiceForm => ({name, description, rules, category, model, is_active});
  return <form className="rcl-card" aria-label={title} onSubmit={e => { e.preventDefault(); onSave(fields(v)); }}><fieldset disabled={busy}>
    <button type="button" className="button-text rcl-back" onClick={onCancel}><ArrowLeft aria-hidden="true"/>Back to services</button><h2>{title}</h2>
    <div className="rcl-fields"><label>Name<input required minLength={3} maxLength={120} value={v.name} onChange={e => setV({...v, name: e.target.value})}/></label>
      <label>Group<select value={v.category} onChange={e => setV({...v, category: e.target.value})}>{Object.entries(data.categories).map(([k, label]) => <option key={k} value={k}>{label}</option>)}</select></label>
      <label>How it is paid<select value={v.model} onChange={e => setV({...v, model: e.target.value as ServiceForm["model"]})}>{Object.entries(data.models).map(([k, label]) => <option key={k} value={k}>{label}</option>)}</select>
        <small>Subscription: providers pay RECLAIM monthly, requesters post free, and the two settle the service fee directly.</small></label></div>
    <label>Description<textarea required rows={3} minLength={10} maxLength={2000} value={v.description} onChange={e => setV({...v, description: e.target.value})}/></label>
    <label>Safety rules<textarea required rows={6} value={v.rules} onChange={e => setV({...v, rules: e.target.value})}/><small>One per line. Requesters and providers both see these.</small></label>
    <label className="rcl-check"><input type="checkbox" checked={v.is_active} onChange={e => setV({...v, is_active: e.target.checked})}/><span><strong>Offer this service</strong></span></label>
    <div className="form-actions"><button className="button-primary">{busy ? "Saving…" : "Save service"}</button><button type="button" className="button-secondary" onClick={onCancel}>Cancel</button></div>
  </fieldset></form>;
}

const blankCity = {name: "", state: "", aliases: "", latitude: "", longitude: "", is_active: true};
function Cities({rows, busy, save, canManage}: Shared & {rows: City[]}) {
  const [form, setForm] = useState<(typeof blankCity & {id?: string; version?: number}) | null>(null);
  async function submit(e: FormEvent) {
    e.preventDefault(); if (!form) return;
    const {id, version, ...rest} = form;
    if (await save(id ? `cities/${id}` : "cities", id ? "PUT" : "POST", {...rest, aliases: form.aliases.split(","), ...(id ? {version} : {})}, `${form.name} saved.`)) setForm(null);
  }
  if (form) return <form className="rcl-card" aria-label="City details" onSubmit={e => void submit(e)}><fieldset disabled={busy}>
    <button type="button" className="button-text rcl-back" onClick={() => setForm(null)}><ArrowLeft aria-hidden="true"/>Back to cities</button>
    <h2>{form.id ? `Edit ${form.name}` : "Add a city"}</h2>
    <div className="rcl-fields"><label>City<input required minLength={2} maxLength={120} value={form.name} onChange={e => setForm({...form, name: e.target.value})}/></label>
      <label>State<input required minLength={2} maxLength={80} value={form.state} onChange={e => setForm({...form, state: e.target.value})}/></label>
      <label>Other names<input value={form.aliases} onChange={e => setForm({...form, aliases: e.target.value})}/><small>Older spellings, separated by commas, so people can still find the city.</small></label>
      <label>Latitude<input type="number" required min={6} max={38} step="0.00001" value={form.latitude} onChange={e => setForm({...form, latitude: e.target.value})}/><small>City centre. Used to find the next nearest provider.</small></label>
      <label>Longitude<input type="number" required min={68} max={98} step="0.00001" value={form.longitude} onChange={e => setForm({...form, longitude: e.target.value})}/></label></div>
    <label className="rcl-check"><input type="checkbox" checked={form.is_active} onChange={e => setForm({...form, is_active: e.target.checked})}/><span><strong>Serve this city</strong></span></label>
    <div className="form-actions"><button className="button-primary">{busy ? "Saving…" : "Save city"}</button></div>
  </fieldset></form>;
  return <section className="rcl-card"><header><div><h2>Cities served</h2><p className="muted">Distances are straight-line, between city centres. They decide who is offered an unanswered case next.</p></div>
    {canManage && <button type="button" className="button-primary" onClick={() => setForm({...blankCity})}><Plus aria-hidden="true"/>Add city</button>}</header>
    <div className="table-scroll"><table className="rcl-table"><thead><tr><th>City</th><th>State</th><th>Nearest cities</th><th>Status</th><th aria-label="Actions"/></tr></thead>
      <tbody>{rows.map(x => <tr key={x.id}><td><strong><MapPin aria-hidden="true"/>{x.name}</strong>{x.aliases.length > 0 && <small>Also {x.aliases.join(", ")}</small>}</td><td>{x.state}</td><td>{x.nearest.map(n => `${n.name} (${n.km} km)`).join(", ") || "—"}</td>
        <td><span className={`rcl-pill ${x.is_active ? "is-on" : ""}`}>{x.is_active ? "Served" : "Off"}</span></td>
        <td>{canManage && <button type="button" className="button-text" aria-label={`Edit ${x.name}`} onClick={() => setForm({id: x.id, version: x.version, name: x.name, state: x.state, aliases: x.aliases.join(", "), latitude: x.latitude, longitude: x.longitude, is_active: x.is_active})}>Edit</button>}</td></tr>)}</tbody></table></div></section>;
}

const blankOffer = {name: "", free_months: 12, max_providers: "", starts_on: new Date().toISOString().slice(0, 10), ends_on: "", is_active: true};
const shortDay = (x: string | null) => x ? new Date(`${x}T00:00:00`).toLocaleDateString("en-IN", {day: "numeric", month: "short", year: "numeric"}) : "";

/** Free subscription months for newly approved providers: "First 1000 providers: 1 year free", or "Join by 31 March: 1 year free". */
function Offers({rows, busy, save, canManage}: Shared & {rows: Offer[]}) {
  const [form, setForm] = useState<(typeof blankOffer & {id?: string; version?: number}) | null>(null);
  async function submit(e: FormEvent) {
    e.preventDefault(); if (!form) return;
    const {id, version, ...rest} = form;
    const body = {...rest, max_providers: rest.max_providers === "" ? null : Number(rest.max_providers), ends_on: rest.ends_on || null, ...(id ? {version} : {})};
    if (await save(id ? `offers/${id}` : "offers", id ? "PUT" : "POST", body, `${form.name} saved.`)) setForm(null);
  }
  if (form) return <form className="rcl-card" aria-label="Offer" onSubmit={e => void submit(e)}><fieldset disabled={busy}>
    <button type="button" className="button-text rcl-back" onClick={() => setForm(null)}><ArrowLeft aria-hidden="true"/>Back to offers</button>
    <h2>{form.id ? `Edit ${form.name}` : "Add an offer"}</h2>
    <div className="rcl-fields"><label className="rcl-wide">Name<input required minLength={3} maxLength={120} placeholder="Launch: first 1000 providers free for a year" value={form.name} onChange={e => setForm({...form, name: e.target.value})}/><small>Providers see this name on their subscription.</small></label>
      <label>Free months<input type="number" required min={1} max={36} value={form.free_months} onChange={e => setForm({...form, free_months: Number(e.target.value)})}/></label>
      <label>For the first … providers<input type="number" min={1} placeholder="No limit" value={form.max_providers} onChange={e => setForm({...form, max_providers: e.target.value})}/><small>Leave empty for no limit.</small></label>
      <label>Starts<input type="date" required value={form.starts_on} onChange={e => setForm({...form, starts_on: e.target.value})}/></label>
      <label>Ends<input type="date" min={form.starts_on} value={form.ends_on} onChange={e => setForm({...form, ends_on: e.target.value})}/><small>Leave empty to run until you switch it off.</small></label></div>
    <label className="rcl-check"><input type="checkbox" checked={form.is_active} onChange={e => setForm({...form, is_active: e.target.checked})}/><span><strong>Running</strong></span></label>
    <div className="form-actions"><button className="button-primary">{busy ? "Saving…" : "Save offer"}</button></div>
  </fieldset></form>;
  return <section className="rcl-card"><header><div><h2>Offers</h2><p className="muted">A provider approved while an offer runs gets its free months once, automatically. Paid months start after the free ones.</p></div>
    {canManage && <button type="button" className="button-primary" onClick={() => setForm({...blankOffer})}><Plus aria-hidden="true"/>Add offer</button>}</header>
    {rows.length ? <div className="table-scroll"><table className="rcl-table"><thead><tr><th>Offer</th><th>Free</th><th>Places used</th><th>Runs</th><th>Status</th><th aria-label="Actions"/></tr></thead>
      <tbody>{rows.map(o => <tr key={o.id}><td><strong>{o.name}</strong></td><td>{o.free_months === 12 ? "1 year" : `${o.free_months} months`}</td>
        <td>{o.used}{o.max_providers ? ` of ${o.max_providers.toLocaleString("en-IN")}` : ""}</td><td>{shortDay(o.starts_on)}{o.ends_on ? ` – ${shortDay(o.ends_on)}` : " onwards"}</td>
        <td><span className={`rcl-pill ${o.is_active ? "is-on" : ""}`}>{o.is_active ? "Running" : "Off"}</span></td>
        <td>{canManage && <button type="button" className="button-text" aria-label={`Edit ${o.name}`} onClick={() => setForm({id: o.id, version: o.version, name: o.name, free_months: o.free_months, max_providers: o.max_providers ? String(o.max_providers) : "",
          starts_on: o.starts_on, ends_on: o.ends_on || "", is_active: o.is_active})}>Edit</button>}</td></tr>)}</tbody></table></div>
      : <p className="muted">No offers yet. For example: “First 1000 providers: 12 months free”.</p>}</section>;
}
