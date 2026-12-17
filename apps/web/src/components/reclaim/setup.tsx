"use client";
/* RECLAIM › Setup (staff): open or close the marketplace, commission and time limits, the services, and the places served (cities, towns, areas and temples),
   including what providers suggest. */
import {useCallback, useEffect, useState, type FormEvent} from "react";
import {ArrowLeft, Lightbulb, MapPin, Pencil, Plus, ShieldCheck, Upload} from "lucide-react";
import {api} from "@/lib/api";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {CardRow, ChoicePicker, CityPicker, Modal, groupChoices, type Choice} from "./pickers";
import "./reclaim.css";

const toChoices = (x: Record<string, string>): Choice[] => Object.entries(x).map(([value, label]) => ({value, label}));

type Settings = {is_open: boolean; commission_percent: string; review_days: number; reminder_days: number[]; provider_response_hours: number; auto_approve: boolean; subscription_fee: string; version: number};
type Service = {id: string; code: string; name: string; description: string; rules: string[]; category: string; model: "commission" | "subscription"; is_active: boolean; version: number;
  proposal: "" | "pending" | "approved" | "declined"; proposal_note: string; proposed_by: string};
type City = {id: string; name: string; state: string; district: string; kind: "city" | "town" | "area" | "temple"; parent_id: string | null; parent: string; aliases: string[]; latitude: string; longitude: string;
  is_active: boolean; version: number; geonames_id: number | null; proposal: "" | "pending" | "approved" | "declined"; proposal_note: string; proposed_by: string; temple_id?: number | null; pincode?: string};
type Offer = {id: string; name: string; free_months: number; max_providers: number | null; starts_on: string; ends_on: string | null; is_active: boolean; version: number; used: number};
type Setup = {offers: Offer[]; settings: Settings; services: Service[]; cities: City[]; can_manage: boolean; categories: Record<string, string>; models: Record<string, string>; kinds: Record<string, string>};
type Save = (path: string, method: "PUT" | "POST", body: unknown, done: string) => Promise<boolean>;
const TABS = [["settings", "Settings"], ["services", "Services"], ["offers", "Offers"], ["cities", "Places"]] as const;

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
    <div className="page-heading"><div><p className="eyebrow">SevaSutra</p><h1>Setup</h1><p className="muted">SevaSutra connects people and businesses with checked providers: temple services and rites, family care, and business help. Set what it offers, where, and on what terms.</p></div>
      {data && <span className={`rcl-pill ${data.settings.is_open ? "is-on" : ""}`}>{data.settings.is_open ? "Open" : "Closed"}</span>}</div>
    <div className="rcl-tabs" role="tablist" aria-label="SevaSutra setup">{TABS.map(([key, label]) => <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => { setTab(key); setError(null); setNotice(""); }}>{label}</button>)}</div>
    <ErrorMessage error={error}/>{notice && <p role="status" className="success-notice">{notice}</p>}
    {!data && !error ? <p className="muted">Loading SevaSutra setup…</p> : null}
    {data && !data.can_manage && <p className="rcl-note">You can view this setup. A RECLAIM Manager can change it.</p>}
    {data && tab === "settings" && <SettingsForm key={data.settings.version} value={data.settings} {...shared}/>}
    {data && tab === "services" && <Services data={data} {...shared}/>}
    {data && tab === "offers" && <Offers rows={data.offers} {...shared}/>}
    {data && tab === "cities" && <Cities rows={data.cities} kinds={data.kinds} {...shared}/>}
  </div>;
}

type Shared = {busy: boolean; save: Save; canManage: boolean};

function SettingsForm({value, busy, save, canManage}: Shared & {value: Settings}) {
  const [v, setV] = useState({...value, reminder_days: value.reminder_days.join(", ")});
  const submit = (e: FormEvent) => { e.preventDefault(); void save("settings", "PUT", {...v, reminder_days: v.reminder_days.split(",").map(x => x.trim()).filter(Boolean).map(Number)}, "Settings saved."); };
  return <form className="rcl-card" onSubmit={submit}><fieldset disabled={busy || !canManage}>
    <label className="rcl-check"><input type="checkbox" checked={v.is_open} onChange={e => setV({...v, is_open: e.target.checked})}/><span><strong>SevaSutra is open</strong><small>When closed, no one can register or post a new request. Work already agreed continues. Keep it closed until registration is ready.</small></span></label>
    <label className="rcl-check"><input type="checkbox" checked={v.auto_approve} onChange={e => setV({...v, auto_approve: e.target.checked})}/><span><strong>Approve business providers automatically when the GST check passes</strong><small>The GSTIN must be active on the GST register and the legal name must match. People who apply, and anything flagged, wait for a reviewer. Needs Cashfree set up on the server.</small></span></label>
    <div className="rcl-fields">
      <label>Commission (%)<input type="number" min={0} max={50} step="0.01" required value={v.commission_percent} onChange={e => setV({...v, commission_percent: e.target.value})}/><small>Taken from the provider&apos;s payout. Each agreement keeps the rate it was awarded at.</small></label>
      <label>Provider subscription (₹ a month)<input type="number" min={0} max={100000} step="1" required value={v.subscription_fee} onChange={e => setV({...v, subscription_fee: e.target.value})}/><small>For providers of subscription services such as poojas and rites. Requesters never pay to post.</small></label>
      <label>Provider must respond within (hours)<input type="number" min={1} max={168} required value={v.provider_response_hours} onChange={e => setV({...v, provider_response_hours: Number(e.target.value)})}/><small>While nobody responds, each further period shows the request about 20 km further out (and at least in the next nearest place).</small></label>
      <label>Requester reviews work within (days)<input type="number" min={2} max={30} required value={v.review_days} onChange={e => setV({...v, review_days: Number(e.target.value)})}/><small>After this a RECLAIM Manager decides. Money is never released automatically.</small></label>
      <label>Remind the requester on days<input required pattern="\s*\d+\s*(,\s*\d+\s*)*" value={v.reminder_days} onChange={e => setV({...v, reminder_days: e.target.value})}/><small>Separate days with commas, for example 3, 6.</small></label>
    </div>
    {canManage && <div className="form-actions"><button className="button-primary">{busy ? "Saving…" : "Save settings"}</button></div>}
  </fieldset></form>;
}

type ServiceForm = {name: string; description: string; rules: string; category: string; model: "commission" | "subscription"; is_active: boolean};

function Services({data, busy, save, canManage}: Shared & {data: Setup}) {
  const [adding, setAdding] = useState(false); const [editing, setEditing] = useState("");
  const listed = data.services.filter(s => s.proposal !== "pending" && s.proposal !== "declined");
  const suggested = data.services.filter(s => s.proposal === "pending");
  const groups = Object.entries(data.categories).map(([key, label]) => [key, label, listed.filter(s => s.category === key)] as const).filter(([, , list]) => list.length);
  const open = listed.find(s => s.id === editing);
  return <div className="rcl-stack">
    {adding && <ServiceEditor title="Add a service" data={data} busy={busy} value={{name: "", description: "", rules: "", category: "temple", model: "subscription", is_active: true}}
      onCancel={() => setAdding(false)} onSave={v => save("services", "POST", {...v, rules: v.rules.split("\n")}, `${v.name} added.`).then(ok => { if (ok) setAdding(false); })}/>}
    {open && <ServiceEditor key={`${open.id}:${open.version}`} title={`Edit ${open.name}`} data={data} busy={busy} value={{...open, rules: open.rules.join("\n")}} onCancel={() => setEditing("")}
      onSave={v => save(`services/${open.id}`, "PUT", {...v, rules: v.rules.split("\n"), version: open.version}, `${v.name} saved.`).then(ok => { if (ok) setEditing(""); })}/>}
    {suggested.length > 0 && <Suggestions title="Services suggested by providers" busy={busy} save={save} canManage={canManage} rows={suggested.map(s => ({id: s.id, name: s.name, version: s.version, by: s.proposed_by,
      text: `${data.categories[s.category] || s.category}. ${s.description}`}))} path="services" withModel models={data.models}/>}
    {canManage && <div><button type="button" className="button-primary" onClick={() => setAdding(true)}><Plus aria-hidden="true"/>Add service</button></div>}
    {groups.map(([key, label, list]) => <div key={key} className="rcl-stack">
        <CardRow name={label} className="rcl-group" title={<h2>{label} <span className="rcl-count">{list.filter(s => s.is_active).length} of {list.length} offered</span></h2>}>
          {list.map(s => <ServiceCard key={`${s.id}:${s.version}`} value={s} canManage={canManage} editing={s.id === editing} onEdit={() => setEditing(s.id)}/>)}</CardRow></div>)}
  </div>;
}

function ServiceCard({value, canManage, editing, onEdit}: {value: Service; canManage: boolean; editing: boolean; onEdit: () => void}) {
  return <article className={`rcl-card rcl-service-card${editing ? " is-editing" : ""}`}><header><h3>{value.name}</h3><span className={`rcl-pill ${value.is_active ? "is-on" : ""}`}>{value.is_active ? "Offered" : "Off"}</span></header>
    <p className="rcl-clamp">{value.description}</p><p className="muted">{value.model === "subscription" ? "Provider subscription; paid through SevaSutra without commission." : "Paid through SevaSutra, with commission."}</p>
    <details><summary><ShieldCheck aria-hidden="true"/>Safety rules</summary><ul>{value.rules.map(r => <li key={r}>{r}</li>)}</ul></details>
    {canManage && <div className="rcl-card-foot"><button type="button" className="button-secondary" onClick={onEdit} aria-label={`Edit ${value.name}`}><Pencil aria-hidden="true"/>Edit</button></div>}</article>;
}

function ServiceEditor({title, value, data, busy, onSave, onCancel}: {title: string; value: ServiceForm; data: Setup; busy: boolean; onSave: (v: ServiceForm) => void; onCancel: () => void}) {
  const [v, setV] = useState(value);
  const fields = ({name, description, rules, category, model, is_active}: ServiceForm): ServiceForm => ({name, description, rules, category, model, is_active});
  return <Modal title={title} onClose={onCancel} keep><form className="rcl-editor" aria-label={title} onSubmit={e => { e.preventDefault(); onSave(fields(v)); }}><fieldset disabled={busy}>
    <div className="rcl-fields"><label>Name<input required minLength={3} maxLength={120} value={v.name} onChange={e => setV({...v, name: e.target.value})}/></label>
      <div className="rcl-field"><ChoicePicker label="Group" value={v.category} onChange={x => setV({...v, category: x})} choices={groupChoices(data.categories)}/></div>
      <div className="rcl-field"><ChoicePicker label="How it is paid" value={v.model} onChange={x => setV({...v, model: x as ServiceForm["model"]})} choices={toChoices(data.models)}/>
        <small>Subscription: providers pay SevaSutra monthly, requesters post free, and the two settle the service fee directly.</small></div></div>
    <label>Description<textarea required rows={3} minLength={10} maxLength={2000} value={v.description} onChange={e => setV({...v, description: e.target.value})}/></label>
    <label>Safety rules<textarea required rows={6} value={v.rules} onChange={e => setV({...v, rules: e.target.value})}/><small>One per line. Requesters and providers both see these.</small></label>
    <label className="rcl-check"><input type="checkbox" checked={v.is_active} onChange={e => setV({...v, is_active: e.target.checked})}/><span><strong>Offer this service</strong></span></label>
    <div className="form-actions"><button className="button-primary">{busy ? "Saving…" : "Save service"}</button><button type="button" className="button-secondary" onClick={onCancel}>Cancel</button></div>
  </fieldset></form></Modal>;
}

type Suggested = {id: string; name: string; version: number; by: string; text: string};

/** What providers suggested: approve (it joins the list for every provider, and the suggester's own list) or decline with a reason they see. */
function Suggestions({title, rows, path, busy, save, canManage, withModel, models}: Shared & {title: string; rows: Suggested[]; path: "services" | "cities"; withModel?: boolean; models?: Record<string, string>}) {
  const [declining, setDeclining] = useState(""); const [note, setNote] = useState(""); const [model, setModel] = useState<Record<string, string>>({});
  return <section className="rcl-card"><h2><Lightbulb aria-hidden="true"/>{title} <span className="rcl-count">{rows.length}</span></h2>
    <ul className="rcl-reviews">{rows.map(x => <li key={x.id}><strong>{x.name}</strong><span className="muted">Suggested by {x.by || "a provider"}. {x.text}</span>
      {canManage && (declining === x.id
        ? <form className="rcl-row" onSubmit={e => { e.preventDefault(); void save(`${path}/${x.id}/proposal`, "POST", {action: "decline", note, version: x.version}, `${x.name} declined.`).then(ok => { if (ok) { setDeclining(""); setNote(""); } }); }}>
            <label className="rcl-wide">Reason the provider will see<input required minLength={10} maxLength={1000} value={note} onChange={e => setNote(e.target.value)}/></label>
            <button className="button-danger" disabled={busy}>Decline</button><button type="button" className="button-text" onClick={() => setDeclining("")}>Cancel</button></form>
        : <div className="rcl-row">
            {withModel && models && <div className="rcl-field"><ChoicePicker label="How it is paid" value={model[x.id] || "commission"} onChange={m => setModel({...model, [x.id]: m})} choices={toChoices(models)}/></div>}
            <button type="button" className="button-primary" disabled={busy} onClick={() => void save(`${path}/${x.id}/proposal`, "POST", {action: "approve", model: model[x.id] || "commission", version: x.version}, `${x.name} added for every provider.`)}>Approve {x.name}</button>
            <button type="button" className="button-secondary" onClick={() => { setDeclining(x.id); setNote(""); }}>Decline</button></div>)}</li>)}</ul></section>;
}

const blankCity = {name: "", state: "Maharashtra", district: "", kind: "town" as City["kind"], parent_id: "", aliases: "", latitude: "", longitude: "", is_active: true};
const IMPORT_HELP = "One place per line: name, kind (city, town, area or temple), district, state, town it is in (for an area or temple), latitude, longitude, other names separated by ;";

/** Cities, towns, and the areas, villages and temples within them. Requesters see a place once a checked provider serves it. */
function Cities({rows, kinds, busy, save, canManage}: Shared & {rows: City[]; kinds: Record<string, string>}) {
  const [form, setForm] = useState<(typeof blankCity & {id?: string; version?: number}) | null>(null);
  const [q, setQ] = useState(""); const [importing, setImporting] = useState(false); const [text, setText] = useState(""); const [problem, setProblem] = useState("");
  const listed = rows.filter(x => x.proposal !== "pending" && x.proposal !== "declined");
  const suggested = rows.filter(x => x.proposal === "pending");
  const needle = q.trim().toLowerCase();
  const shown = listed.filter(x => !needle || `${x.name} ${x.district} ${x.state} ${x.parent} ${x.aliases.join(" ")}`.toLowerCase().includes(needle));
  const parents = (state: string) => listed.filter(x => (x.kind === "city" || x.kind === "town") && x.state.toLowerCase() === state.trim().toLowerCase());
  async function submit(e: FormEvent) {
    e.preventDefault(); if (!form) return;
    const {id, version, ...rest} = form;
    if (await save(id ? `cities/${id}` : "cities", id ? "PUT" : "POST", {...rest, parent_id: (rest.kind === "area" || rest.kind === "temple") && rest.parent_id ? rest.parent_id : null, aliases: form.aliases.split(","), ...(id ? {version} : {})}, `${form.name} saved.`)) setForm(null);
  }
  async function runImport(e: FormEvent) {
    e.preventDefault(); setProblem("");
    const lines = text.split("\n").map(l => l.trim()).filter(Boolean);
    const rowsOut = []; 
    for (const [n, line] of lines.entries()) {
      const [name, kind, district, state, parent, lat, lng, other] = line.split(",").map(x => (x || "").trim());
      if (!name || !["city", "town", "area", "temple"].includes(kind) || !state || !lat || !lng) { setProblem(`Line ${n + 1} is incomplete. ${IMPORT_HELP}`); return; }
      const up = parent ? listed.find(x => (x.kind === "city" || x.kind === "town") && x.name.toLowerCase() === parent.toLowerCase() && x.state.toLowerCase() === state.toLowerCase()) : undefined;
      if (parent && !up) { setProblem(`Line ${n + 1}: "${parent}" is not a listed city or town in ${state}. Add it first, or put it earlier in the list and import twice.`); return; }
      rowsOut.push({name, kind, district, state, parent_id: up?.id ?? null, latitude: lat, longitude: lng, aliases: (other || "").split(";").map(x => x.trim()).filter(Boolean), is_active: true});
    }
    if (await save("cities/import", "POST", {rows: rowsOut}, `${rowsOut.length} line${rowsOut.length > 1 ? "s" : ""} imported. Places already listed were skipped.`)) { setImporting(false); setText(""); }
  }
  if (form) return <form className="rcl-card" aria-label="Place details" onSubmit={e => void submit(e)}><fieldset disabled={busy}>
    <button type="button" className="button-text rcl-back" onClick={() => setForm(null)}><ArrowLeft aria-hidden="true"/>Back to places</button>
    <h2>{form.id ? `Edit ${form.name}` : "Add a place"}</h2>
    <div className="rcl-fields"><label>Name<input required minLength={2} maxLength={120} value={form.name} onChange={e => setForm({...form, name: e.target.value})}/></label>
      <div className="rcl-field"><ChoicePicker label="Kind" value={form.kind} onChange={x => setForm({...form, kind: x as City["kind"]})} choices={toChoices(kinds)}/></div>
      <label>District<input maxLength={80} value={form.district} onChange={e => setForm({...form, district: e.target.value})}/></label>
      <label>State<input required minLength={2} maxLength={80} value={form.state} onChange={e => setForm({...form, state: e.target.value})}/></label>
      {(form.kind === "area" || form.kind === "temple") && <div className="rcl-field"><CityPicker label="In the town or city" title="Which town is it in?" empty="None" cities={parents(form.state)} value={form.parent_id}
          onChange={id => { const up = listed.find(x => x.id === id);
            setForm({...form, parent_id: id, district: form.district || up?.district || "", latitude: form.latitude || up?.latitude || "", longitude: form.longitude || up?.longitude || ""}); }}/>
        <small>For example Redi is in Vengurla.</small></div>}
      <label>Other names<input value={form.aliases} onChange={e => setForm({...form, aliases: e.target.value})}/><small>Older spellings and temple names, separated by commas, so people can find it (Redi Ganpati, Aravli).</small></label>
      <label>Latitude<input type="number" required min={6} max={38} step="0.00001" value={form.latitude} onChange={e => setForm({...form, latitude: e.target.value})}/><small>Centre of the place. Decides which places count as nearby.</small></label>
      <label>Longitude<input type="number" required min={68} max={98} step="0.00001" value={form.longitude} onChange={e => setForm({...form, longitude: e.target.value})}/></label></div>
    <label className="rcl-check"><input type="checkbox" checked={form.is_active} onChange={e => setForm({...form, is_active: e.target.checked})}/><span><strong>Listed</strong><small>Providers can choose it; requesters see it once a provider serves it.</small></span></label>
    <div className="form-actions"><button className="button-primary">{busy ? "Saving…" : "Save place"}</button></div>
  </fieldset></form>;
  return <div className="rcl-stack">
    {suggested.length > 0 && <Suggestions title="Places suggested by providers" busy={busy} save={save} canManage={canManage} path="cities"
      rows={suggested.map(x => ({id: x.id, name: x.name, version: x.version, by: x.proposed_by,
        text: `${kinds[x.kind]}${x.parent ? ` in ${x.parent}` : ""}, ${[x.district, x.state].filter(Boolean).join(", ")}.${x.proposal_note ? ` “${x.proposal_note}”` : ""} Its position is the town's until you edit it.`}))}/>}
    {importing && <form className="rcl-card" aria-label="Import places" onSubmit={e => void runImport(e)}><fieldset disabled={busy}><h2>Import places</h2>
      <p className="muted">{IMPORT_HELP}. For example:<br/><code>Mochemad, area, Sindhudurg, Maharashtra, Vengurla, 15.83000, 73.64000, Mochemad beach</code></p>
      <label>Places<textarea required rows={8} value={text} onChange={e => setText(e.target.value)}/></label>{problem && <p className="error-box">{problem}</p>}
      <div className="form-actions"><button className="button-primary">{busy ? "Importing…" : "Import"}</button><button type="button" className="button-secondary" onClick={() => setImporting(false)}>Cancel</button></div></fieldset></form>}
    <section className="rcl-card"><header><div><h2>Places</h2><p className="muted">Cities, towns, and the areas, villages and temples within them. Providers choose their native place and the places they serve; requesters see a place once a checked provider serves it. Distances are straight-line.</p></div>
      {canManage && <div className="rcl-row"><button type="button" className="button-primary" onClick={() => setForm({...blankCity})}><Plus aria-hidden="true"/>Add place</button>
        <button type="button" className="button-secondary" onClick={() => setImporting(true)}><Upload aria-hidden="true"/>Import</button></div>}</header>
      <label>Search places<input type="search" value={q} onChange={e => setQ(e.target.value)} placeholder="Name, district, state or other name"/></label>
      <p className="muted">{shown.length > 100 ? `Showing 100 of ${shown.length} places. Search to find others.` : `${shown.length} of ${listed.length} places`}</p>
      <div className="table-scroll"><table className="rcl-table"><thead><tr><th>Place</th><th>Kind</th><th>District, state</th><th>From</th><th>Status</th><th aria-label="Actions"/></tr></thead>
        <tbody>{shown.slice(0, 100).map(x => <tr key={x.id}><td><strong><MapPin aria-hidden="true"/>{x.name}</strong>{x.parent && <small>In {x.parent}</small>}{x.aliases.length > 0 && <small>Also {x.aliases.join(", ")}</small>}</td>
          <td>{kinds[x.kind]}</td><td>{[x.district, x.state].filter(Boolean).join(", ")}</td><td>{x.geonames_id ? <a href={`https://www.geonames.org/${x.geonames_id}`} target="_blank" rel="noreferrer">GeoNames</a> : x.temple_id ? "Temple list" : x.pincode ? "Post office list" : "SevaSutra"}</td>
          <td><span className={`rcl-pill ${x.is_active ? "is-on" : ""}`}>{x.is_active ? "Listed" : "Off"}</span></td>
          <td>{canManage && <button type="button" className="button-text" aria-label={`Edit ${x.name}`} onClick={() => setForm({id: x.id, version: x.version, name: x.name, state: x.state, district: x.district, kind: x.kind,
            parent_id: x.parent_id || "", aliases: x.aliases.join(", "), latitude: x.latitude, longitude: x.longitude, is_active: x.is_active})}>Edit</button>}</td></tr>)}</tbody></table></div></section></div>;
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
