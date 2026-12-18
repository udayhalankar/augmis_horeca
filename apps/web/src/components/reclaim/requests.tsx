"use client";
/* RECLAIM requests (asking for a service): my requests, a new or changed request, and one request with the responses to choose from. */
import {useCallback, useEffect, useState, type FormEvent} from "react";
import Link from "next/link";
import {useParams, useRouter, useSearchParams} from "next/navigation";
import {ArrowLeft, Building2, CalendarDays, CheckCircle2, Inbox, MapPin, Phone, Plus, Trash2} from "lucide-react";
import {api} from "@/lib/api";
import {PortalFrame, Problem, day, rupees, usePortal} from "./portal";
import {JobPanel, type Job} from "./job";
import {RatingLine, ReviewForm, ReviewItem, type Rating, type Review} from "./profile";
import {History, type Event} from "./history";
import {tryLocation} from "./location";
import {CityPicker, DayPicker, Expander, ServicePicker, WhenPicker, usePlaces} from "./pickers";

export type MyRequest = CaseSummary & {responses: number; waiting: number};
export type CaseSummary = {id: string; code: string; status: string; status_text: string; service: string; service_id: string; category: string; model: "commission" | "subscription";
  city: string; city_id: string; title: string; details: string; locality: string; preferred_date: string | null; budget: string | null; published_at: string | null; created_at: string} & Care;
/** Family care: the kind of place, when care starts and ends, the person's age and special needs, and the attendant the family would prefer. */
export type Care = {place_type: string; place_type_text: string; starts_at: string | null; ends_at: string | null; needs: string[]; needs_text: string[]; needs_note: string;
  person_age: number | null; attendant: string; attendant_text: string};
/** "Mon, 22 Dec, 9:00 am" in the reader's own time */
export const when = (x: string) => new Date(x).toLocaleString("en-IN", {weekday: "short", day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit"});
/** "6 hours", "2 days 4 hours" */
export function lasts(from: string, to: string) {
  const h = Math.round((new Date(to).getTime() - new Date(from).getTime()) / 36e5 * 2) / 2; if (h <= 0) return "";
  const d = Math.floor(h / 24), r = h - d * 24; const part = (n: number, w: string) => n ? `${n} ${w}${n === 1 ? "" : "s"}` : "";
  return [part(d, "day"), part(r, "hour")].filter(Boolean).join(" ");
}
/** The family care lines of a request, for the facts lists of requester, provider and staff. */
export function careFacts(c: Care): [string, string][] {
  if (!c.starts_at || !c.ends_at) return [];
  return [["Kind of place", c.place_type_text || "—"], ["Care starts", when(c.starts_at)], ["Care ends", `${when(c.ends_at)} (${lasts(c.starts_at, c.ends_at)})`],
    ["Person's age", c.person_age ? `${c.person_age} years` : "—"], ["Attendant preferred", c.attendant_text || "No preference"],
    ["Special needs", [...c.needs_text, c.needs_note].filter(Boolean).join("; ") || "None given"]];
}
type Response = {id: string; provider: string; provider_id: string; rating: Rating; provider_city: string; price: string; kind: "accept" | "counter"; included: string[]; note: string; available_on: string | null; status: string; created_at: string;
  contact?: {name: string; phone: string; email: string}};
type Mine = CaseSummary & {address: string; contact_phone: string; flags: string[]; review_note: string; version: number; payment_pending: boolean; job: Job | null; responses: Response[]; history?: Event[]; review: Review | null; can_review: boolean; can_cancel: boolean; can_remove: boolean};
const tone = (s: string) => s === "open" ? "is-on" : ["in_review", "returned", "delivered", "disputed"].includes(s) ? "is-wait" : s === "accepted" || s === "closed" ? "is-good" : "";
export const StatusPill = ({c}: {c: {status: string; status_text: string}}) => <span className={`rcl-pill ${tone(c.status)}`}>{c.status_text}</span>;

export function CaseCard({c, href, extra}: {c: CaseSummary; href: string; extra?: React.ReactNode}) {
  return <Link href={href} className="rcl-card rcl-case"><header><span className="rcl-eyebrow">{c.service}</span><StatusPill c={c}/></header><h3>{c.title}</h3>
    <p className="rcl-meta"><MapPin aria-hidden="true"/>{c.locality}, {c.city}{c.starts_at ? <><CalendarDays aria-hidden="true"/>{when(c.starts_at)}</> : c.preferred_date && <><CalendarDays aria-hidden="true"/>{day(c.preferred_date)}</>}</p>{extra}</Link>;
}

export function ReclaimRequests() { return <PortalFrame><RequestsPage/></PortalFrame>; }

const REMOVABLE = ["cancelled", "rejected"];

function RequestsPage() {
  const {me} = usePortal(); const [items, setItems] = useState<MyRequest[] | null>(null); const [error, setError] = useState<unknown>(null);
  useEffect(() => { void api.request<{items: MyRequest[]}>("/reclaim/portal/requests").then(r => setItems(r.items)).catch(setError); }, []);
  const [removing, setRemoving] = useState(""); const [busy, setBusy] = useState(false);
  async function remove(id: string) {
    setBusy(true); setError(null);
    try { await api.request(`/reclaim/portal/requests/${id}/remove`, "POST", {}); setItems(x => (x || []).filter(c => c.id !== id)); setRemoving(""); } catch (x) { setError(x); } finally { setBusy(false); }
  }
  return <><div className="rcl-title"><h1>My requests</h1>{me.can_request && me.is_open && <Link className="button-primary" href="/reclaim-portal/requests/new"><Plus aria-hidden="true"/>Ask for a service</Link>}</div>
    <Problem error={error}/>{!items && !error && <p>Loading…</p>}
    {items && !items.length && <section className="rcl-card rcl-empty"><p>You have not asked for anything yet.</p>{me.can_request && me.is_open && <Link className="button-primary" href="/reclaim-portal/requests/new">Ask for a service</Link>}</section>}
    <div className="rcl-stack">{items?.map(c => <div key={c.id} className="rcl-case-row"><CaseCard c={c} href={`/reclaim-portal/requests/${c.id}`}
        extra={<p className="rcl-meta">{c.responses === 1 ? "1 response" : `${c.responses} responses`}</p>}/>
      {c.waiting > 0 && <Link className="rcl-responses-in" href={`/reclaim-portal/requests/${c.id}#responses`}><Inbox aria-hidden="true"/>Responses received ({c.waiting})</Link>}
      {REMOVABLE.includes(c.status) && (removing === c.id
        ? <span className="rcl-remove rcl-confirm">Remove from your list?<button type="button" className="button-text danger" disabled={busy} onClick={() => void remove(c.id)}>Yes, remove</button>
          <button type="button" className="button-text" onClick={() => setRemoving("")}>No</button></span>
        : <button type="button" className="rcl-remove" aria-label={`Remove ${c.title}`} onClick={() => setRemoving(c.id)}><Trash2 aria-hidden="true"/>Remove</button>)}</div>)}</div></>;
}

type Form = {service_id: string; city_id: string; title: string; details: string; locality: string; address: string; preferred_date: string; budget: string;
  place_type: string; start_day: string; start_time: string; end_day: string; end_time: string; needs: string[]; needs_note: string; person_age: string; attendant: string};
const pad = (n: number) => String(n).padStart(2, "0");
const isoDay = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
/** a day and HH:MM in the person's own time, as an exact moment */
const moment = (d: string, t: string) => d && t ? new Date(`${d}T${t}:00`).toISOString() : null;
const parts = (x: string | null) => { if (!x) return ["", ""]; const d = new Date(x); return [isoDay(d), `${pad(d.getHours())}:${pad(d.getMinutes())}`]; };
const LANDMARK: Record<string, string> = {home: "e.g. Kothrud, near the bus depot", hospital: "e.g. Ruby Hall Clinic, Sassoon Road", worship: "e.g. Dagdusheth Ganpati temple",
  bank: "e.g. SBI, Deccan Gymkhana branch", government: "e.g. RTO office, Sangamwadi", travel: "e.g. Pune railway station", school: "e.g. Fergusson College", shopping: "e.g. Laxmi Road", other: "e.g. the place and the area"};

export function ReclaimNewRequest() { return <PortalFrame><RequestForm/></PortalFrame>; }
export function ReclaimEditRequest() { return <PortalFrame><RequestForm edit/></PortalFrame>; }

function RequestForm({edit}: {edit?: boolean}) {
  const {me} = usePortal(); const router = useRouter(); const {id} = useParams<{id?: string}>();
  const params = useSearchParams(); const picked = params.get("service") || ""; const place = params.get("place") || "";   // from Home or Places with providers
  const [v, setV] = useState<Form>({service_id: me.services.some(s => s.id === picked) ? picked : "", city_id: place, title: "", details: "", locality: "", address: "", preferred_date: "", budget: "",
    place_type: "", start_day: "", start_time: "", end_day: "", end_time: "", needs: [], needs_note: "", person_age: "", attendant: "any"});
  const [near, setNear] = useState<{city: string; items: {name: string; near: string}[]}>({city: "", items: []});
  useEffect(() => {   // temples near the chosen place, suggested for "Area or temple"
    if (!v.city_id) return;
    let live = true; api.request<{items: {name: string; near: string}[]}>(`/reclaim/portal/places/${v.city_id}/temples`).then(r => { if (live) setNear({city: v.city_id, items: r.items}); }).catch(() => undefined);
    return () => { live = false; };
  }, [v.city_id]);
  const temples = near.city === v.city_id ? near.items : [];
  const [version, setVersion] = useState(0); const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!edit || !id) return;
    void api.request<Mine>(`/reclaim/portal/requests/${id}`).then(c => { const [start_day, start_time] = parts(c.starts_at), [end_day, end_time] = parts(c.ends_at);
      setV({service_id: c.service_id, city_id: c.city_id, title: c.title, details: c.details, locality: c.locality, address: c.address, preferred_date: c.preferred_date || "", budget: c.budget || "",
        place_type: c.place_type, start_day, start_time, end_day, end_time, needs: c.needs, needs_note: c.needs_note,
        person_age: c.person_age ? String(c.person_age) : "", attendant: c.attendant || "any"}); setVersion(c.version); }).catch(setError);
  }, [edit, id]);
  const service = me.services.find(s => s.id === v.service_id);
  const family = service?.category === "family";
  const [opened, setOpened] = useState<"" | "place" | "start" | "end" | "date">("");   // one of kind of place, start, end or date is open at a time
  const toggle = (x: typeof opened) => () => setOpened(o => o === x ? "" : x);
  const starts = moment(v.start_day, v.start_time), ends = moment(v.end_day, v.end_time);
  // only places where a checked provider offers this service (or any service, before one is chosen), directly or in the town an area or temple is in;
  // the request's own place always stays, so a temple or area found by search shows once picked
  const all = usePlaces();
  const serves = (id?: string | null) => !!id && !!me.served[id] && (!v.service_id || me.served[id].includes(v.service_id));
  const places = (all || []).filter(c => c.id === v.city_id || serves(c.id) || serves(c.parent_id));
  const where = places.find(c => c.id === v.city_id);
  const field = (key: keyof Form) => ({value: v[key], onChange: (e: {target: {value: string}}) => setV({...v, [key]: e.target.value})});
  async function submit(e: FormEvent) {
    e.preventDefault(); setError(null);
    if (!v.service_id) { setError(new Error("Choose a service.")); return; }
    if (!v.city_id) { setError(new Error("Choose where it is needed.")); return; }
    if (family && !v.person_age) { setError(new Error("Give the age of the person who needs care.")); return; }
    if (family && !v.place_type) { setError(new Error("Choose the kind of place: home, hospital, temple…")); return; }
    if (family && (!starts || !ends)) { setError(new Error("Choose the day and time care starts and ends.")); return; }
    if (family && starts && ends && ends <= starts) { setError(new Error("Care must end after it starts.")); return; }
    setBusy(true);
    const {start_day, start_time, end_day, end_time, ...rest} = v; void start_day; void start_time; void end_day; void end_time;
    const body = {...rest, preferred_date: family ? null : v.preferred_date || null, budget: v.budget || null,
      ...(family ? {starts_at: starts, ends_at: ends, person_age: Number(v.person_age)}
        : {place_type: "", starts_at: null, ends_at: null, needs: [], needs_note: "", person_age: null, attendant: "any"})};
    try {
      const c = edit ? await api.request<Mine>(`/reclaim/portal/requests/${id}`, "PUT", {...body, version})
        : await api.request<Mine>("/reclaim/portal/requests", "POST", {...body, location: await tryLocation()});   // shared if the person allows; only staff see it
      router.replace(`/reclaim-portal/requests/${c.id}`);
    } catch (x) { setError(x); setBusy(false); }
  }
  const today = new Date().toISOString().slice(0, 10); const ahead = new Date(); ahead.setDate(ahead.getDate() + 364); const yearAhead = ahead.toISOString().slice(0, 10);
  if (!me.has_photo) return <><h1>Ask for a service</h1><section className="rcl-card"><p>Take your live photo first. SevaSutra checks that every account belongs to a real person.</p>
    <div><Link className="button-primary" href="/reclaim-portal/photo">Take your live photo</Link></div></section></>;
  return <><Link className="button-text rcl-back" href={edit ? `/reclaim-portal/requests/${id}` : "/reclaim-portal/requests"}><ArrowLeft aria-hidden="true"/>Back</Link>
    <h1>{edit ? "Change your request" : "Ask for a service"}</h1>{!edit && <p className="muted">Posting is free. Checked providers in your city see it and send you a price; you choose one.</p>}
    <form method="post" className="rcl-form" onSubmit={e => void submit(e)}><fieldset disabled={busy} className="rcl-plain">
      <fieldset className="rcl-section"><legend>What do you need?</legend>
        <div className="rcl-field"><ServicePicker services={me.services} categories={me.categories} value={v.service_id} onChange={id => setV({...v, service_id: id})}/>
          {service && <small>{service.description} You pay through SevaSutra when you choose a provider; SevaSutra holds it and pays them when you accept the work.</small>}</div>
        <label>Short title<input required minLength={5} maxLength={120} placeholder={service?.category === "ancestral" ? "e.g. Shraddh for my father at Trimbakeshwar" : "e.g. Collect papers from our office"} {...field("title")}/></label>
        <label>Details<textarea required rows={5} minLength={20} maxLength={3000} {...field("details")}/><small>What should be done, for whom, and anything the provider should bring or know. Do not put phone numbers here.</small></label>
        {service && <details className="rcl-rules"><summary>Safety rules for this service</summary><ul>{service.rules.map(r => <li key={r}>{r}</li>)}</ul></details>}
      </fieldset>
      <fieldset className="rcl-section"><legend>Where and when</legend><div className="rcl-fields">
        <div className="rcl-field"><CityPicker cities={places} value={v.city_id} onChange={x => setV({...v, city_id: x})} label="Where" title="Where is it needed?" areas="portal" temples/>
          {where && !serves(where.id) && !serves(where.parent_id) && <small>No checked provider works here yet. Providers in nearby places see your request if no one answers in time.</small>}
          {all && !places.length && <small>No provider serves {service ? `“${service.name}”` : "any place"} yet. SevaSutra lists a place once a checked provider works there.</small>}</div>
        {family && <div className="rcl-wide"><Expander label="Kind of place" value={me.care.place_types[v.place_type] || ""} placeholder="Home, hospital, temple…" icon={<Building2 aria-hidden="true"/>}
          open={opened === "place"} onToggle={toggle("place")}>
          <div className="rcl-chips" role="radiogroup" aria-label="Kind of place">{Object.entries(me.care.place_types).map(([key, text]) =>
            <button key={key} type="button" role="radio" aria-checked={v.place_type === key} className={`rcl-chip${v.place_type === key ? " is-dark" : ""}`} onClick={() => { setV({...v, place_type: key}); setOpened(""); }}>{text}</button>)}</div></Expander></div>}
        <label>{family ? "Area, or the hospital, temple or office" : "Area or temple"}<input required minLength={2} maxLength={120} placeholder={family ? LANDMARK[v.place_type] || LANDMARK.home : "e.g. Trimbakeshwar, or Kothrud"}
            list={!family || v.place_type === "worship" ? "rcl-temples-near" : undefined} autoComplete="off" {...field("locality")}/>
          <small>Providers see this.{family ? " Name the hospital, temple or office and its area." : temples.length > 0 && " Start typing to see temples nearby."}</small>
          <datalist id="rcl-temples-near">{temples.map(t => <option key={t.name} value={t.name}>{t.near}</option>)}</datalist></label>
        <label className="rcl-wide">Exact address<textarea rows={2} maxLength={500} {...field("address")}/><small>Only the provider you choose sees it.</small></label>
        <small className="rcl-wide">The provider you choose gets the mobile number you registered with, once you deposit the payment.</small>
        {family ? <>
          <div className="rcl-wide"><WhenPicker label="Care starts" day={v.start_day} time={v.start_time} min={today} max={yearAhead} open={opened === "start"} onToggle={toggle("start")}
            onChange={(d, t) => setV({...v, start_day: d, start_time: t, end_day: d && (!v.end_day || v.end_day < d) ? d : v.end_day})}/></div>
          <div className="rcl-wide rcl-field"><WhenPicker label="Care ends" day={v.end_day} time={v.end_time} min={v.start_day || today} max={yearAhead} open={opened === "end"} onToggle={toggle("end")}
            onChange={(d, t) => setV({...v, end_day: d, end_time: t})}/>
            {starts && ends && <small role="status">{ends > starts ? `Care for ${lasts(starts, ends)}.` : "Care must end after it starts."}</small>}</div></>
        : <div className="rcl-wide"><DayPicker label="Preferred date" day={v.preferred_date} onChange={x => setV({...v, preferred_date: x})} min={today} max={yearAhead} anyLabel="Any date"
            open={opened === "date"} onToggle={toggle("date")}/></div>}
        <label>Your budget in ₹<input type="number" inputMode="decimal" required min={1} step="1" {...field("budget")}/><small>What you will pay. Providers can accept it, or offer their own price.</small></label>
      </div></fieldset>
      {family && <fieldset className="rcl-section"><legend>About the person</legend>
        <div className="rcl-fields">
          <label>Age of the person<input type="number" inputMode="numeric" required min={1} max={120} step={1} placeholder="e.g. 78" {...field("person_age")}/>
            <small>Helps the attendant prepare.</small></label>
          <div className="rcl-field"><p className="rcl-legend" id="rcl-attendant">Attendant you would prefer</p>
            <div className="rcl-chips" role="radiogroup" aria-labelledby="rcl-attendant">{Object.entries(me.care.attendants).map(([key, text]) =>
              <button key={key} type="button" role="radio" aria-checked={v.attendant === key} className={`rcl-chip${v.attendant === key ? " is-dark" : ""}`}
                onClick={() => setV({...v, attendant: key})}>{text}</button>)}</div>
            <small>Attendants see your preference before they respond.</small></div>
        </div>
        <div className="rcl-choices" role="group" aria-label="Special needs"><p className="rcl-legend">Special needs (tick all that apply)</p>
          {Object.entries(me.care.needs).map(([key, text]) => <label key={key} className="rcl-choice"><input type="checkbox" checked={v.needs.includes(key)}
            onChange={() => setV({...v, needs: v.needs.includes(key) ? v.needs.filter(x => x !== key) : [...v.needs, key]})}/><span><strong>{text}</strong></span></label>)}</div>
        <label>Other needs, or what the attendant should know<textarea rows={3} maxLength={500} placeholder="e.g. speaks only Marathi; takes medicine at 2 pm; needs a wheelchair-friendly taxi" {...field("needs_note")}/>
          <small>The providers who can respond see this. Do not put phone numbers here. Every family care attendant has a police verification checked by SevaSutra.</small></label>
      </fieldset>}
      <Problem error={error}/>
      <div className="form-actions"><button className="button-primary">{busy ? "Sending…" : edit ? "Save and send" : "Post request"}</button></div>
    </fieldset></form></>;
}

export function ReclaimRequest() { return <PortalFrame><RequestPage/></PortalFrame>; }

function RequestPage() {
  const {id} = useParams<{id: string}>(); const router = useRouter(); const [c, setC] = useState<Mine | null>(null); const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false); const [confirm, setConfirm] = useState("");
  const load = useCallback(() => api.request<Mine>(`/reclaim/portal/requests/${id}`).then(setC).catch(setError), [id]);
  useEffect(() => { void load(); }, [load]);
  async function act(path: string, body: unknown = {}) {
    setBusy(true); setError(null);
    try { setC(await api.request<Mine>(`/reclaim/portal/requests/${id}/${path}`, "POST", body)); setConfirm(""); } catch (x) { setError(x); } finally { setBusy(false); }
  }
  async function remove() {
    setBusy(true); setError(null);
    try { await api.request(`/reclaim/portal/requests/${id}/remove`, "POST", {}); router.push("/reclaim-portal/requests"); } catch (x) { setError(x); setBusy(false); }
  }
  const back = <Link className="button-text rcl-back" href="/reclaim-portal/requests"><ArrowLeft aria-hidden="true"/>My requests</Link>;
  if (!c) return <>{back}<Problem error={error}/>{!error && <p>Loading…</p>}</>;
  const chosen = c.responses.find(r => r.status === "accepted");
  const waiting = c.responses.filter(r => r.status === "sent");
  const canChange = ["in_review", "returned"].includes(c.status) || (c.status === "open" && !c.responses.some(r => r.status === "sent"));
  return <>{back}<div className="rcl-title"><div><p className="rcl-eyebrow">{c.code} · {c.service}</p><h1>{c.title}</h1></div><StatusPill c={c}/></div>
    <Problem error={error}/>
    {c.status === "in_review" && <p className="rcl-note">SevaSutra is checking this request before providers see it{c.flags.length ? `: ${c.flags.join(" ")}` : "."}</p>}
    {c.status === "returned" && <div className="rcl-status is-returned" role="status"><div><strong>SevaSutra asked you to change this request.</strong>{c.review_note && <p>“{c.review_note}”</p>}</div></div>}
    {c.status === "rejected" && <div className="rcl-status is-rejected" role="status"><div><strong>SevaSutra did not accept this request.</strong>{c.review_note && <p>“{c.review_note}”</p>}</div></div>}
    {chosen && <section className="rcl-card rcl-chosen"><h2><CheckCircle2 aria-hidden="true"/>You chose {chosen.provider}</h2><p>{rupees(chosen.price)}{chosen.available_on && ` · ${day(chosen.available_on)}`}</p>
      {chosen.contact ? <p className="rcl-contact"><Phone aria-hidden="true"/><a href={`tel:${chosen.contact.phone}`}>{chosen.contact.name}: {chosen.contact.phone}</a> · <a href={`mailto:${chosen.contact.email}`}>{chosen.contact.email}</a></p>
        : c.payment_pending ? <><p className="muted">Deposit {rupees(chosen.price)} with SevaSutra so the work can go ahead. SevaSutra holds it and releases it to {chosen.provider} only after you accept the completed work. Contact details are exchanged once it is deposited. (Pilot: no money moves.)</p>
          <div className="rcl-row"><button type="button" className="button-primary" disabled={busy} onClick={() => void act("pay")}>Deposit {rupees(chosen.price)}</button></div></> : null}</section>}
    {chosen && (c.review || c.can_review) && <section className="rcl-card" id="review"><h2>{c.review ? "Your rating" : `Rate ${chosen.provider}`}</h2>
      {c.review ? <ul className="rcl-reviews"><ReviewItem r={c.review} by={chosen.provider}/></ul> : <ReviewForm caseId={c.id} provider={chosen.provider} onDone={x => setC(x as Mine)}/>}</section>}
    {c.job && chosen && <JobPanel job={c.job} side="requester" caseId={c.id} status={c.status} other={chosen.provider} onChange={setC as (x: unknown) => void}/>}
    {c.status === "open" && <section className="rcl-card" id="responses"><h2>Responses{waiting.length > 0 && ` (${waiting.length})`}</h2>
      {!waiting.length ? <p className="muted">No responses yet. Providers in {c.city} can see your request; if nobody answers soon, it is shown in nearby cities too.</p>
        : <ul className="rcl-responses">{waiting.map(r => <li key={r.id}><div><strong><Link href={`/reclaim-portal/providers/${r.provider_id}`}>{r.provider}</Link></strong><RatingLine rating={r.rating}/><small>{r.provider_city}{r.available_on && ` · can do it on ${day(r.available_on)}`}</small>
              <span className={`rcl-pill ${r.kind === "accept" ? "is-good" : "is-wait"}`}>{r.kind === "accept" ? "Accepts your budget and date" : "Offers different terms"}</span>
              {r.included.length > 0 && <small>Includes: {r.included.join(", ")}</small>}{r.note && <p>“{r.note}”</p>}</div>
            <div className="rcl-offer"><strong>{rupees(r.price)}</strong>{confirm === r.id ? <span className="rcl-confirm">Choose {r.provider} at {rupees(r.price)}? Next you deposit the amount with SevaSutra; it is released to them only after you accept the work. Once chosen, the request cannot be cancelled.<button type="button" className="button-primary" disabled={busy} onClick={() => void act("accept", {response_id: r.id, version: c.version})}>Yes, choose</button><button type="button" className="button-text" onClick={() => setConfirm("")}>No</button></span>
              : <button type="button" className="button-primary" onClick={() => setConfirm(r.id)}>Choose {r.provider}</button>}</div></li>)}</ul>}</section>}
    <section className="rcl-card"><h2>Your request</h2><dl className="rcl-facts">
      {([["Service", c.service], ["Where", `${c.locality}, ${c.city}`], ["Exact address", c.address || "—"],
        ...(c.starts_at ? careFacts(c) : [["Preferred date", c.preferred_date ? day(c.preferred_date) : "Flexible"]]),
        ["Budget", rupees(c.budget)], ["Details", c.details]] as [string, string][]).map(([k, x]) => <div key={k}><dt>{k}</dt><dd>{x}</dd></div>)}</dl>
      <div className="rcl-row">{canChange && <Link className="button-secondary" href={`/reclaim-portal/requests/${c.id}/edit`}>Change</Link>}
        {c.can_cancel && (confirm === "cancel" ? <span className="rcl-confirm">Cancel this request?<button type="button" className="button-text danger" disabled={busy} onClick={() => void act("cancel")}>Yes, cancel</button><button type="button" className="button-text" onClick={() => setConfirm("")}>No</button></span>
          : <button type="button" className="button-text danger" onClick={() => setConfirm("cancel")}>Cancel request</button>)}
        {c.can_remove && (confirm === "remove" ? <span className="rcl-confirm">Remove it from your list?<button type="button" className="button-text danger" disabled={busy} onClick={() => void remove()}>Yes, remove</button><button type="button" className="button-text" onClick={() => setConfirm("")}>No</button></span>
          : <button type="button" className="button-secondary" onClick={() => setConfirm("remove")}><Trash2 aria-hidden="true"/>Remove from my list</button>)}</div></section>
    <History events={c.history}/></>;
}
