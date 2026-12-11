"use client";
/* RECLAIM accounts: registration (a person or a business), joining a provider's team, account details,
   the application to offer services (PAN, documents, services, cities) and the team page. */
import {useCallback, useEffect, useRef, useState, type FormEvent} from "react";
import Link from "next/link";
import {useParams, useRouter} from "next/navigation";
import {Building2, Check, Copy, FileText, Trash2, Upload, User, UserPlus} from "lucide-react";
import {ApiError} from "@nexahoreca/api-client";
import {api} from "@/lib/api";
import {PortalFrame, Problem, PublicFrame, StatusBanner, day, signIn, usePortal, type Service} from "./portal";
import {DocumentViewer, type Viewable} from "./document-viewer";

type City = {id: string; name: string; state: string};
type Options = {password_rule: string; password_min_length: number; categories: Record<string, string>; services: Service[]; cities: City[]};
type Holder = "individual" | "business";
type Profile = {holder: Holder; legal_name: string; trade_name: string; gstin: string; contact_name: string; phone: string; address: string; pincode: string; city_id: string};
const blank: Profile = {holder: "individual", legal_name: "", trade_name: "", gstin: "", contact_name: "", phone: "", address: "", pincode: "", city_id: ""};
const RITUAL = ["temple", "ancestral", "shanti", "home"];
const toggle = (list: string[], id: string) => list.includes(id) ? list.filter(x => x !== id) : [...list, id];

/** Name, contact and address: the same for registering and for changing account details. */
function ProfileFields({v, set, cities, locked}: {v: Profile; set: (v: Profile) => void; cities: City[]; locked?: boolean}) {
  const field = (key: keyof Profile) => ({value: v[key], onChange: (e: {target: {value: string}}) => set({...v, [key]: e.target.value})});
  const business = v.holder === "business";
  return <>
    {!locked && <div className="rcl-segment" role="radiogroup" aria-label="I am registering">
      {([["individual", "As a person", User], ["business", "As a business", Building2]] as const).map(([key, label, Icon]) =>
        <label key={key} className={v.holder === key ? "is-on" : ""}><input type="radio" name="holder" checked={v.holder === key} onChange={() => set({...v, holder: key})}/><Icon aria-hidden="true"/>{label}</label>)}</div>}
    <fieldset className="rcl-section"><legend>{business ? "Business" : "About you"}</legend><div className="rcl-fields">
      <label>{business ? "Registered business name" : "Full name"}<input required minLength={2} maxLength={200} autoComplete={business ? "organization" : "name"} {...field("legal_name")}/></label>
      {business && <><label>Trading name <span className="muted">(if different)</span><input maxLength={200} {...field("trade_name")}/></label>
        <label>GSTIN<input required minLength={15} maxLength={15} pattern="[0-9A-Za-z]{15}" className="rcl-mono" {...field("gstin")} onChange={e => set({...v, gstin: e.target.value.toUpperCase()})}/><small>Checked against the GST register.</small></label>
        <label>Contact person<input required minLength={2} maxLength={150} autoComplete="name" {...field("contact_name")}/></label></>}
      <label>Mobile number<input required type="tel" inputMode="tel" maxLength={16} autoComplete="tel" {...field("phone")}/><small>10-digit Indian mobile number. Shared only with a provider you choose.</small></label>
      <label>City<select required {...field("city_id")}><option value="">Choose a city</option>{cities.map(c => <option key={c.id} value={c.id}>{c.name}, {c.state}</option>)}</select></label>
      <label className="rcl-wide">Address<textarea required rows={2} minLength={10} maxLength={500} autoComplete="street-address" {...field("address")}/></label>
      <label>PIN code<input required inputMode="numeric" pattern="[1-9][0-9]{5}" maxLength={6} autoComplete="postal-code" {...field("pincode")}/></label>
    </div></fieldset></>;
}

export function ReclaimRegister() {
  const router = useRouter(); const [options, setOptions] = useState<Options | null>(null); const [closed, setClosed] = useState(false);
  const [v, setV] = useState<Profile>(blank); const [email, setEmail] = useState(""); const [password, setPassword] = useState(""); const [again, setAgain] = useState(""); const [terms, setTerms] = useState(false); const [offer, setOffer] = useState(false);
  const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false);
  useEffect(() => { void api.request<Options>("/reclaim/public/options").then(setOptions).catch((e: unknown) => e instanceof ApiError && e.status === 404 ? setClosed(true) : setError(e)); }, []);
  async function submit(e: FormEvent) {
    e.preventDefault(); setError(null);
    if (password !== again) { setError(new Error("The two passwords do not match.")); return; }
    setBusy(true);
    try { await api.request("/reclaim/public/register", "POST", {...v, email: email.trim(), password, accept_terms: terms}); await signIn(email, password); router.replace(offer ? "/reclaim-portal/offer" : "/reclaim-portal"); }
    catch (x) { setError(x); setBusy(false); }
  }
  if (closed) return <PublicFrame><h1>Create a RECLAIM account</h1><p className="rcl-note">RECLAIM is not taking registrations at the moment. Please check again soon.</p></PublicFrame>;
  if (!options) return <PublicFrame><Problem error={error}/>{!error && <p>Loading…</p>}</PublicFrame>;
  return <PublicFrame><h1>Create a RECLAIM account</h1><p className="muted">One account to ask for services, and to offer your own if you wish.</p>
    <form method="post" className="rcl-form" onSubmit={e => void submit(e)}><fieldset disabled={busy} className="rcl-plain">
      <ProfileFields v={v} set={setV} cities={options.cities}/>
      <fieldset className="rcl-section"><legend>Your sign-in</legend><div className="rcl-fields">
        <label className="rcl-wide">Email<input type="email" required maxLength={254} autoComplete="email" value={email} onChange={e => setEmail(e.target.value)}/></label>
        <label>Password<input type="password" required minLength={options.password_min_length} maxLength={128} autoComplete="new-password" value={password} onChange={e => setPassword(e.target.value)}/><small>{options.password_rule}</small></label>
        <label>Password again<input type="password" required minLength={options.password_min_length} maxLength={128} autoComplete="new-password" value={again} onChange={e => setAgain(e.target.value)}/></label>
      </div></fieldset>
      <section className="rcl-section"><label className="rcl-check"><input type="checkbox" checked={offer} onChange={e => setOffer(e.target.checked)}/>
        <span><strong>I also want to offer my services</strong><small>For priests, helpers and businesses. After creating your account you choose your services and cities and upload your PAN and ID; RECLAIM checks them.</small></span></label></section>
      <section className="rcl-section"><label className="rcl-check"><input type="checkbox" required checked={terms} onChange={e => setTerms(e.target.checked)}/>
        <span>I will ask only for services I have the right to ask for, share only documents I may share, and follow RECLAIM&apos;s safety rules for each service.</span></label></section>
      <Problem error={error}/>
      <div className="form-actions"><button className="button-primary">{busy ? "Creating…" : "Create account"}</button></div>
      <p className="rcl-switch">Already registered? <Link href="/reclaim-login">Sign in</Link></p>
    </fieldset></form></PublicFrame>;
}

type Invitation = {business: string; email: string; full_name: string; password_rule: string; password_min_length: number};

export function ReclaimJoin() {
  const router = useRouter(); const {token} = useParams<{token: string}>();
  const [invite, setInvite] = useState<Invitation | null>(null); const [name, setName] = useState("");
  const [password, setPassword] = useState(""); const [again, setAgain] = useState(""); const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false);
  useEffect(() => { void api.request<Invitation>(`/reclaim/public/invitations/${token}`).then(x => { setInvite(x); setName(x.full_name); }).catch(setError); }, [token]);
  async function submit(e: FormEvent) {
    e.preventDefault(); setError(null); if (!invite) return;
    if (password !== again) { setError(new Error("The two passwords do not match.")); return; }
    setBusy(true);
    try { await api.request(`/reclaim/public/invitations/${token}/accept`, "POST", {full_name: name, password}); await signIn(invite.email, password); router.replace("/reclaim-portal"); }
    catch (x) { setError(x); setBusy(false); }
  }
  if (!invite) return <PublicFrame><h1>Join a RECLAIM team</h1><Problem error={error}/>{!error && <p>Checking your invitation…</p>}</PublicFrame>;
  return <PublicFrame><h1>Join {invite.business} on RECLAIM</h1><p className="muted">You were invited as a team member. Set your password to accept.</p>
    <form method="post" className="rcl-form rcl-card" onSubmit={e => void submit(e)}><fieldset disabled={busy} className="rcl-plain">
      <label>Email<input value={invite.email} readOnly autoComplete="username"/></label>
      <label>Your full name<input required minLength={2} maxLength={150} autoComplete="name" value={name} onChange={e => setName(e.target.value)}/></label>
      <label>Password<input type="password" required minLength={invite.password_min_length} maxLength={128} autoComplete="new-password" value={password} onChange={e => setPassword(e.target.value)}/><small>{invite.password_rule}</small></label>
      <label>Password again<input type="password" required minLength={invite.password_min_length} maxLength={128} autoComplete="new-password" value={again} onChange={e => setAgain(e.target.value)}/></label>
      <Problem error={error}/><div className="form-actions"><button className="button-primary">{busy ? "Joining…" : "Join the team"}</button></div>
    </fieldset></form></PublicFrame>;
}

type Doc = {id: string; kind: "pan" | "id_proof" | "qualification" | "other"; filename: string; content_type: string; size: number; created_at: string};
type Account = Profile & {requested_service_ids: string[]; requested_services: string[]; id: string; code: string; status: string; provider_status: string; email: string; city: string; services: string[]; work_cities: string[]; service_ids: string[];
  city_ids: string[]; experience: string; qualification: string; pan_last4: string; subscribed_until: string | null; version: number; documents: Doc[]; can_apply: boolean};
const useAccount = () => {
  const [a, setA] = useState<Account | null>(null); const [error, setError] = useState<unknown>(null);
  const load = useCallback(() => api.request<Account>("/reclaim/portal/business").then(x => { setA(x); setError(null); }).catch(setError), []);
  useEffect(() => { void load(); }, [load]);
  return {a, setA, error, setError, load};
};

export function ReclaimAccount() { return <PortalFrame><AccountPage/></PortalFrame>; }

function AccountPage() {
  const {me, reload} = usePortal(); const {a, setA, error, setError} = useAccount();
  const [edit, setEdit] = useState<Profile | null>(null); const [notice, setNotice] = useState(""); const [busy, setBusy] = useState(false);
  if (me.account.role !== "owner") return <><h1>Account</h1><p className="muted">You are a team member of {me.account.name}. The account owner manages its details.</p></>;
  if (!a) return <><h1>Account</h1><Problem error={error}/></>;
  async function save(e: FormEvent) {
    e.preventDefault(); if (!edit || !a) return; setBusy(true); setError(null); setNotice("");
    try { setA(await api.request<Account>("/reclaim/portal/business", "PUT", {...edit, version: a.version})); setEdit(null); setNotice("Saved."); await reload(); }
    catch (x) { setError(x); } finally { setBusy(false); }
  }
  return <><h1>Account</h1><StatusBanner me={me}/>{notice && <p role="status" className="success-notice">{notice}</p>}<Problem error={error}/>
    {edit ? <form method="post" className="rcl-form" onSubmit={e => void save(e)}><fieldset disabled={busy} className="rcl-plain">
        <ProfileFields v={edit} set={setEdit} cities={me.cities} locked/>
        {a.provider_status === "approved" && edit.holder === "business" && <p className="rcl-note">Changing the GSTIN or registered name sends your provider approval back for checking.</p>}
        <div className="form-actions"><button className="button-primary">{busy ? "Saving…" : "Save"}</button><button type="button" className="button-secondary" onClick={() => setEdit(null)}>Cancel</button></div></fieldset></form>
      : <section className="rcl-card"><dl className="rcl-facts">
          {([["Account", `${a.code} · ${a.holder === "business" ? "Business" : "Person"}`], [a.holder === "business" ? "Registered name" : "Name", a.legal_name],
            ...(a.holder === "business" ? [["Trading name", a.trade_name || "—"], ["GSTIN", a.gstin], ["Contact", a.contact_name]] : []),
            ["Mobile", a.phone], ["Sign-in email", a.email], ["Address", `${a.address}, ${a.pincode}`], ["City", a.city]] as [string, string][]).map(([k, x]) => <div key={k}><dt>{k}</dt><dd>{x}</dd></div>)}</dl>
          <div><button type="button" className="button-secondary" onClick={() => setEdit({holder: a.holder, legal_name: a.legal_name, trade_name: a.trade_name, gstin: a.gstin, contact_name: a.contact_name,
            phone: a.phone, address: a.address, pincode: a.pincode, city_id: a.city_id})}>Change details</button></div></section>}
    <section className="rcl-card"><h2>Offering services</h2>
      {a.provider_status === "approved" ? <OfferingCard a={a} onSaved={x => { setA(x); setNotice(""); }}/>
        : a.provider_status === "pending" ? <p>RECLAIM is checking your application.</p>
        : <><p className="muted">Priests, helpers and businesses can offer services after RECLAIM checks their PAN and documents.</p><div><Link className="button-primary" href="/reclaim-portal/offer">{a.provider_status === "none" ? "Apply to offer services" : "Update my application"}</Link></div></>}</section></>;
}

/** An approved provider's services and cities, and changing them. */
function OfferingCard({a, onSaved}: {a: Account; onSaved: (a: Account) => void}) {
  const {me} = usePortal();
  const [v, setV] = useState<{service_ids: string[]; city_ids: string[]} | null>(null); const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false); const [saved, setSaved] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const groups = Object.entries(me.categories).map(([key, label]) => [label, me.services.filter(x => x.category === key)] as const).filter(([, list]) => list.length);
  const approvedGroups = new Set(me.services.filter(x => a.service_ids.includes(x.id)).map(x => x.category));
  const later = v ? me.services.filter(x => v.service_ids.includes(x.id) && !a.service_ids.includes(x.id) && !approvedGroups.has(x.category)) : [];
  const needsProof = later.some(x => RITUAL.includes(x.category)) && !a.documents.some(d => d.kind === "qualification");
  async function proof(file: File) {
    setBusy(true); setError(null); const form = new FormData(); form.append("file", file);
    try { const r = await fetch("/api/reclaim/portal/documents?kind=qualification", {method: "POST", body: form}); if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error?.message || "The document could not be uploaded.");
      onSaved(await api.request<Account>("/reclaim/portal/business")); }
    catch (x) { setError(x); } finally { setBusy(false); if (input.current) input.current.value = ""; }
  }
  async function save(e: FormEvent) {
    e.preventDefault(); if (!v) return; setBusy(true); setError(null);
    try { const r = await api.request<Account>("/reclaim/portal/offer", "PUT", {...v, version: a.version}); onSaved(r); setV(null);
      setSaved(r.requested_services.length ? `Saved. ${r.requested_services.join(", ")} will be added once RECLAIM checks it.` : "Saved."); }
    catch (x) { setError(x); } finally { setBusy(false); }
  }
  if (!v) return <>{saved && <p role="status" className="success-notice">{saved}</p>}
    <p>You offer: <strong>{a.services.join(", ")}</strong>, in {a.work_cities.join(", ")}.</p>
    {a.requested_services.length > 0 && <p className="rcl-note">Waiting for RECLAIM to check: {a.requested_services.join(", ")}.</p>}
    <p className="muted">{a.subscribed_until ? `Subscription paid until ${day(a.subscribed_until)}.` : "No active subscription: requests for subscription services (poojas, rites) are not shown to you."}</p>
    <div className="rcl-row"><button type="button" className="button-primary" onClick={() => { setSaved(""); setV({service_ids: [...a.service_ids, ...a.requested_service_ids], city_ids: a.city_ids}); }}>Change services and cities</button>
      <Link className="button-secondary" href="/reclaim-portal/work">Open work</Link><Link className="button-secondary" href="/reclaim-portal/team">Team</Link></div></>;
  return <form method="post" className="rcl-plain" onSubmit={e => void save(e)}><fieldset disabled={busy} className="rcl-plain">
    <p className="muted">Removing a service or city, adding a city, or adding a service in a group you already offer takes effect at once. A service in a new group is added after RECLAIM checks it; everything else keeps working meanwhile.</p>
    {groups.map(([label, list]) => <div key={label} className="rcl-choices" role="group" aria-label={label}><p className="rcl-legend">{label}</p>{list.map(x =>
      <label key={x.id} className="rcl-choice"><input type="checkbox" checked={v.service_ids.includes(x.id)} onChange={() => setV({...v, service_ids: toggle(v.service_ids, x.id)})}/>
        <span><strong>{x.name}</strong><small>{a.service_ids.includes(x.id) ? "You offer this" : v.service_ids.includes(x.id) && !approvedGroups.has(x.category) ? "Will be added after RECLAIM checks it" : x.description}</small></span></label>)}</div>)}
    <p className="rcl-legend">Cities where you work</p>
    <div className="rcl-chips" role="group" aria-label="Cities where you work">{me.cities.map(c => <label key={c.id} className="rcl-chip"><input type="checkbox" checked={v.city_ids.includes(c.id)} onChange={() => setV({...v, city_ids: toggle(v.city_ids, c.id)})}/>{c.name}</label>)}</div>
    {needsProof && <div className="rcl-note"><span>Priest services need proof of your training (a certificate, or a letter from the temple or pathshala).</span>
      <button type="button" className="button-secondary" onClick={() => input.current?.click()}><Upload aria-hidden="true"/>Upload proof</button>
      <input ref={input} type="file" hidden accept="application/pdf,image/*" aria-label="Choose proof of training" onChange={e => { const f = e.target.files?.[0]; if (f) void proof(f); }}/></div>}
    <Problem error={error}/>
    <div className="form-actions"><button className="button-primary" disabled={!v.service_ids.length || !v.city_ids.length || needsProof}>{busy ? "Saving…" : "Save"}</button><button type="button" className="button-secondary" onClick={() => setV(null)}>Cancel</button></div>
  </fieldset></form>;
}

export function ReclaimOffer() { return <PortalFrame><OfferPage/></PortalFrame>; }

const DOC_LABEL: Record<Doc["kind"], string> = {pan: "PAN card", id_proof: "Photo ID", qualification: "Qualification proof", other: "Other document"};

function OfferPage() {
  const {me, reload} = usePortal(); const {a, error, setError, load} = useAccount();
  type Offer = {pan: string; service_ids: string[]; city_ids: string[]; experience: string; qualification: string};
  const [edits, setV] = useState<Offer | null>(null);   // the form starts from what the account already holds
  const v: Offer | null = edits ?? (a ? {pan: "", service_ids: a.service_ids || [], city_ids: a.city_ids || [], experience: a.experience, qualification: a.qualification} : null);
  const [viewing, setViewing] = useState<Viewable | null>(null);
  const [busy, setBusy] = useState(false); const [notice, setNotice] = useState(""); const fileFor = useRef<Doc["kind"]>("pan"); const input = useRef<HTMLInputElement>(null);
  if (me.account.role !== "owner") return <><h1>Offer services</h1><p className="muted">The account owner applies to offer services.</p></>;
  if (!a || !v) return <><h1>Offer services</h1><Problem error={error}/></>;
  const ritual = me.services.some(s => v.service_ids.includes(s.id) && RITUAL.includes(s.category));
  const needed: Doc["kind"][] = ["pan", ...(a.holder === "individual" ? ["id_proof" as const] : []), ...(ritual ? ["qualification" as const] : [])];
  const groups = Object.entries(me.categories).map(([key, label]) => [label, me.services.filter(s => s.category === key)] as const).filter(([, list]) => list.length);
  async function sendFile(file: File) {
    setBusy(true); setError(null);
    const form = new FormData(); form.append("file", file);
    try {
      const r = await fetch(`/api/reclaim/portal/documents?kind=${fileFor.current}`, {method: "POST", body: form});
      if (!r.ok) { const body = await r.json().catch(() => ({})); throw new Error(body.error?.message || "The document could not be uploaded."); }
      await load();
    } catch (x) { setError(x); } finally { setBusy(false); if (input.current) input.current.value = ""; }
  }
  async function removeDoc(id: string) {
    setBusy(true); setError(null);
    try { await api.request(`/reclaim/portal/documents/${id}`, "DELETE"); await load(); } catch (x) { setError(x); } finally { setBusy(false); }
  }
  async function submit(e: FormEvent) {
    e.preventDefault(); if (!a || !v) return; setError(null); setNotice("");
    if (!v.service_ids.length || !v.city_ids.length) { setError(new Error("Choose at least one service and one city.")); return; }
    setBusy(true);
    try { await api.request("/reclaim/portal/provider", "PUT", {...v, version: a.version}); await Promise.all([load(), reload()]); setNotice("Application sent. RECLAIM will check it and let you know."); }
    catch (x) { setError(x); } finally { setBusy(false); }
  }
  if (!a.can_apply) return <><h1>Offer services</h1>{notice && <p role="status" className="success-notice">{notice}</p>}<StatusBanner me={me}/>{a.provider_status === "approved" ? <p>You are approved. <Link href="/reclaim-portal/work">Open work</Link>.</p> : <p className="muted">RECLAIM is checking your application. You will be able to change it if RECLAIM asks.</p>}</>;
  return <><h1>Offer your services</h1><StatusBanner me={me}/>{notice && <p role="status" className="success-notice">{notice}</p>}
    <p className="muted">RECLAIM checks every provider before they can respond to requests. Your PAN and documents are kept encrypted and seen only by RECLAIM staff.</p>
    <form method="post" className="rcl-form" onSubmit={e => void submit(e)}><fieldset disabled={busy} className="rcl-plain">
      <fieldset className="rcl-section"><legend>What you offer</legend>
        {groups.map(([label, list]) => <div key={label} className="rcl-choices" role="group" aria-label={label}><p className="rcl-legend">{label}</p>{list.map(s =>
          <label key={s.id} className="rcl-choice"><input type="checkbox" checked={v.service_ids.includes(s.id)} onChange={() => setV({...v, service_ids: toggle(v.service_ids, s.id)})}/><span><strong>{s.name}</strong><small>{s.description}</small></span></label>)}</div>)}
        <p className="rcl-legend">Cities where you work</p>
        <div className="rcl-chips" role="group" aria-label="Cities where you work">{me.cities.map(c => <label key={c.id} className="rcl-chip"><input type="checkbox" checked={v.city_ids.includes(c.id)} onChange={() => setV({...v, city_ids: toggle(v.city_ids, c.id)})}/>{c.name}</label>)}</div>
        <label>Your experience<textarea required rows={3} minLength={20} maxLength={2000} value={v.experience} onChange={e => setV({...v, experience: e.target.value})}/><small>What similar work you have done, and for how long.</small></label>
        {ritual && <label>Your training as a priest<textarea required rows={3} minLength={20} maxLength={2000} value={v.qualification} onChange={e => setV({...v, qualification: e.target.value})}/><small>Where you trained (pathshala, guru), and the temples or families you serve.</small></label>}
      </fieldset>
      <fieldset className="rcl-section"><legend>PAN and documents</legend>
        <label>PAN<input required minLength={10} maxLength={10} pattern="[A-Za-z]{5}[0-9]{4}[A-Za-z]" className="rcl-mono" autoComplete="off" value={v.pan} onChange={e => setV({...v, pan: e.target.value.toUpperCase()})}/>
          <small>{a.pan_last4 ? `Already given: ending ${a.pan_last4}. Enter it again to send the application.` : a.holder === "business" ? "The business's PAN." : "Your own PAN."}</small></label>
        <ul className="rcl-docs">{needed.concat(["other"]).map(kind => {
          const have = a.documents.filter(d => d.kind === kind);
          return <li key={kind}><div><strong>{DOC_LABEL[kind]}</strong>{kind !== "other" && <small>{have.length ? "" : "Needed"}</small>}
            {have.map(d => <span key={d.id} className="rcl-doc"><FileText aria-hidden="true"/><button type="button" className="button-text" onClick={() => setViewing({url: `/api/reclaim/portal/documents/${d.id}`, title: DOC_LABEL[d.kind], filename: d.filename})}>{d.filename}</button><button type="button" className="button-text danger" aria-label={`Remove ${d.filename}`} onClick={() => void removeDoc(d.id)}><Trash2 aria-hidden="true"/></button></span>)}</div>
            <button type="button" className="button-secondary" onClick={() => { fileFor.current = kind; input.current?.click(); }}><Upload aria-hidden="true"/>Upload</button></li>;
        })}</ul>
        <input ref={input} type="file" hidden accept="application/pdf,image/*" aria-label="Choose a document" onChange={e => { const f = e.target.files?.[0]; if (f) void sendFile(f); }}/>
        {viewing && <DocumentViewer doc={viewing} onClose={() => setViewing(null)}/>}
        <small className="muted">PDF or a photo (JPEG, PNG, GIF, WebP), up to 5 MB each. On a phone you can take a photo or choose a file.</small>
      </fieldset>
      <Problem error={error}/>
      <div className="form-actions"><button className="button-primary">{busy ? "Sending…" : "Send application"}</button></div>
    </fieldset></form></>;
}

type Member = {id: string; full_name: string; email: string; role: "owner" | "member"; status: "active" | "invited" | "expired" | "removed"; invite_expires_at: string | null};
const MEMBER_STATUS = {active: "Active", invited: "Invited", expired: "Invitation expired", removed: "Removed"};

export function ReclaimTeam() { return <PortalFrame><TeamPage/></PortalFrame>; }

function TeamPage() {
  const [team, setTeam] = useState<{limit: number; used: number; members: Member[]} | null>(null); const [name, setName] = useState(""); const [email, setEmail] = useState("");
  const [link, setLink] = useState<{email: string; url: string} | null>(null); const [copied, setCopied] = useState(false); const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false);
  const load = useCallback(() => api.request<{limit: number; used: number; members: Member[]}>("/reclaim/portal/team").then(setTeam).catch(setError), []);
  useEffect(() => { void load(); }, [load]);
  async function invite(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError(null); setLink(null); setCopied(false);
    try { const r = await api.request<{invite_path: string; email: string}>("/reclaim/portal/team", "POST", {email: email.trim(), full_name: name}); setLink({email: r.email, url: window.location.origin + r.invite_path}); setName(""); setEmail(""); await load(); }
    catch (x) { setError(x); } finally { setBusy(false); }
  }
  async function remove(id: string) {
    setBusy(true); setError(null);
    try { await api.request(`/reclaim/portal/team/${id}`, "DELETE"); setConfirm(""); await load(); } catch (x) { setError(x); } finally { setBusy(false); }
  }
  if (!team) return <><h1>Team</h1><Problem error={error}/></>;
  const full = team.used >= team.limit;
  return <><h1>Team</h1><p className="muted">Team members see and work on the requests you share with them. They never see payment details. You can have up to {team.limit}.</p>
    <Problem error={error}/>
    {link && <section className="rcl-card rcl-invite" role="status"><strong>Invitation ready for {link.email}</strong>
      <p>Send this link to them yourself, for example on WhatsApp. It works once and expires in 7 days.</p>
      <div className="rcl-copy"><input readOnly value={link.url} aria-label="Invitation link" onFocus={e => e.target.select()}/>
        <button type="button" className="button-secondary" onClick={() => void navigator.clipboard.writeText(link.url).then(() => setCopied(true))}>{copied ? <Check aria-hidden="true"/> : <Copy aria-hidden="true"/>}{copied ? "Copied" : "Copy link"}</button></div></section>}
    <section className="rcl-card"><header><h2>Members</h2><span className="rcl-pill">{team.used} of {team.limit} places used</span></header>
      <ul className="rcl-list">{team.members.map(x => <li key={x.id}><div><strong>{x.full_name}</strong><small>{x.email}</small></div>
        <span className={`rcl-pill ${x.status === "active" ? "is-on" : ""}`}>{x.role === "owner" ? "Owner" : MEMBER_STATUS[x.status]}</span>
        {x.role === "member" && (x.status === "active" || x.status === "invited") && (confirm === x.id
          ? <span className="rcl-confirm">{x.status === "active" ? "Remove and end their access?" : "Cancel this invitation?"}<button type="button" className="button-text danger" disabled={busy} onClick={() => void remove(x.id)}>Yes</button><button type="button" className="button-text" onClick={() => setConfirm("")}>No</button></span>
          : <button type="button" className="button-text danger" onClick={() => setConfirm(x.id)}>{x.status === "active" ? `Remove ${x.full_name}` : `Cancel invitation for ${x.full_name}`}</button>)}</li>)}</ul></section>
    <form method="post" className="rcl-card" onSubmit={e => void invite(e)}><h2><UserPlus aria-hidden="true"/>Invite a team member</h2>
      {full ? <p className="muted">All places are used. Remove someone or cancel an invitation to invite another person.</p>
        : <fieldset disabled={busy} className="rcl-plain"><div className="rcl-fields">
            <label>Full name<input required minLength={2} maxLength={150} value={name} onChange={e => setName(e.target.value)}/></label>
            <label>Email<input type="email" required maxLength={254} value={email} onChange={e => setEmail(e.target.value)}/></label></div>
          <div className="form-actions"><button className="button-primary">{busy ? "Creating…" : "Create invitation"}</button></div></fieldset>}</form></>;
}
