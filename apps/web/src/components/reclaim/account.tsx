"use client";
/* RECLAIM accounts: registration (a person or a business), joining a provider's team, account details,
   the application to offer services (PAN, documents, services, cities) and the team page. */
import {useCallback, useEffect, useRef, useState, useSyncExternalStore, type FormEvent} from "react";
import Link from "next/link";
import {useParams, useRouter} from "next/navigation";
import {Building2, Check, Copy, FileText, MapPin, Trash2, Upload, User, UserPlus} from "lucide-react";
import {ApiError} from "@nexahoreca/api-client";
import {api} from "@/lib/api";
import {PHONE_TOKEN, PortalFrame, Problem, PublicFrame, StatusBanner, day, signIn, usePortal, type Service} from "./portal";
import {DENIED, canOpenSettings, getLocation, openAppSettings, type Spot} from "./location";
import {COUNTRIES, LivePhoto, countryName, uploadLivePhoto} from "./live-photo";
import {DocumentViewer, type Viewable} from "./document-viewer";
import {ThemePicker} from "./look";
import {MapPreview, PlaceFinder, type Found} from "./place-finder";
import {ChoicePicker, CityPicker, PlacesPicker, groupChoices, placeName, usePlaces, type Place} from "./pickers";

type City = Place;
type Options = {password_rule: string; password_min_length: number; categories: Record<string, string>; services: Service[]};
type Holder = "individual" | "business";
type Profile = {holder: Holder; legal_name: string; trade_name: string; gstin: string; contact_name: string; phone: string; address: string; pincode: string; country: string; city_id: string; city_name: string};
const blank: Profile = {holder: "individual", legal_name: "", trade_name: "", gstin: "", contact_name: "", phone: "", address: "", pincode: "", country: "IN", city_id: "", city_name: ""};
const noSubscribe = () => () => undefined;   // the saved phone token never changes while the page is open
const RITUAL = ["temple", "ancestral", "shanti", "home"];
const toggle = (list: string[], id: string) => list.includes(id) ? list.filter(x => x !== id) : [...list, id];

/** Name, contact and address: the same for registering and for changing account details. */
/** 🇮🇳 from "IN": two regional-indicator letters. */
const flag = (code: string) => code.length === 2 ? String.fromCodePoint(...[...code.toUpperCase()].map(c => 0x1f1a5 + c.charCodeAt(0))) : "🌐";

function ProfileFields({v, set, cities, locked, phone, scope = "portal"}: {v: Profile; set: (v: Profile) => void; cities: City[]; locked?: boolean; phone?: string; scope?: "portal" | "public"}) {
  const field = (key: keyof Profile) => ({value: v[key], onChange: (e: {target: {value: string}}) => set({...v, [key]: e.target.value})});
  const business = v.holder === "business"; const india = v.country === "IN";
  return <>
    {!locked && <div className="rcl-segment" role="radiogroup" aria-label="I am registering">
      {([["individual", "As a person", User], ["business", "As a business", Building2]] as const).map(([key, label, Icon]) =>
        <label key={key} className={v.holder === key ? "is-on" : ""}><input type="radio" name="holder" checked={v.holder === key} onChange={() => set({...v, holder: key, ...(key === "business" ? {country: "IN"} : {})})}/><Icon aria-hidden="true"/>{label}</label>)}</div>}
    <fieldset className="rcl-section"><legend>{business ? "Business" : "About you"}</legend><div className="rcl-fields">
      <label>{business ? "Registered business name" : "Full name"}<input required minLength={2} maxLength={200} autoComplete={business ? "organization" : "name"} {...field("legal_name")}/></label>
      {business && <><label>Trading name <span className="muted">(if different)</span><input maxLength={200} {...field("trade_name")}/></label>
        <label>GSTIN<input required minLength={15} maxLength={15} pattern="[0-9A-Za-z]{15}" className="rcl-mono" {...field("gstin")} onChange={e => set({...v, gstin: e.target.value.toUpperCase()})}/><small>Checked against the GST register.</small></label>
        <label>Contact person<input required minLength={2} maxLength={150} autoComplete="name" {...field("contact_name")}/></label></>}
      {phone ? <div className="rcl-fixed"><span>Mobile number</span><strong>{phone}</strong><small>Verified. You sign in with it. Shared only with a provider you choose.</small></div>
        : <label>Mobile number<input required type="tel" inputMode="tel" maxLength={24} autoComplete="tel" placeholder={india ? "98200 12345" : "+971 50 123 4567"} {...field("phone")}/>
        <small>{india ? "Indian mobile number." : "With your country code."} Shared only with a provider you choose.</small></label>}
      {!business && <div className="rcl-field"><ChoicePicker label="Country where you live" title="Where do you live?" value={v.country} onChange={x => set({...v, country: x})} searchHint="Search, e.g. UAE, USA"
          choices={COUNTRIES.map(([code, name]) => ({value: code, label: name, icon: <span className="rcl-flag" aria-hidden="true">{flag(code)}</span>}))}/>
        {!india && <small>Living abroad? You can ask for services in India from anywhere.</small>}</div>}
      {india ? <div className="rcl-field"><CityPicker cities={cities} value={v.city_id} onChange={x => set({...v, city_id: x})} label="Your city, town or village" title="Where do you live?" areas={scope}/></div>
        : <label>City<input required minLength={2} maxLength={120} autoComplete="address-level2" {...field("city_name")}/></label>}
      <label className="rcl-wide">Address<textarea required rows={2} minLength={10} maxLength={500} autoComplete="street-address" {...field("address")}/></label>
      {india ? <label>PIN code<input required inputMode="numeric" pattern="[1-9][0-9]{5}" maxLength={6} autoComplete="postal-code" {...field("pincode")}/></label>
        : <label>Postal code <span className="muted">(if any)</span><input maxLength={12} autoComplete="postal-code" {...field("pincode")}/></label>}
    </div></fieldset></>;
}

/** Registration, after the mobile number is verified on the sign-in page. The phone's location is required (RECLAIM checks for fraud). */
export function ReclaimRegister() {
  const router = useRouter(); const [options, setOptions] = useState<Options | null>(null); const [closed, setClosed] = useState(false);
  const token = useSyncExternalStore(noSubscribe, () => sessionStorage.getItem(PHONE_TOKEN) || "", () => null);   // null while the server renders
  const [phone, setPhone] = useState(""); const [phoneFailed, setPhoneFailed] = useState(false); const noPhone = token === "" || phoneFailed;
  const [v, setV] = useState<Profile>(blank); const [email, setEmail] = useState(""); const [terms, setTerms] = useState(false); const [offer, setOffer] = useState(false);
  const [place, setPlace] = useState<Spot | null>(null); const [placeError, setPlaceError] = useState(""); const [locating, setLocating] = useState(false);
  const [photo, setPhoto] = useState<Blob | null>(null); const [whatsapp, setWhatsapp] = useState(false); const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false);
  const publicPlaces = usePlaces("public");
  useEffect(() => { void api.request<Options>("/reclaim/public/options").then(setOptions).catch((e: unknown) => e instanceof ApiError && e.status === 404 ? setClosed(true) : setError(e)); }, []);
  useEffect(() => { if (token) void api.request<{phone: string}>("/reclaim/public/phone/registration", "POST", {phone_token: token}).then(r => setPhone(r.phone)).catch(() => setPhoneFailed(true)); }, [token]);
  const locate = useCallback(() => { setLocating(true); setPlaceError(""); getLocation().then(setPlace).catch((x: Error) => setPlaceError(x.message)).finally(() => setLocating(false)); }, []);
  async function submit(e: FormEvent) {
    e.preventDefault(); setError(null);
    if (v.country === "IN" && !v.city_id) { setError(new Error("Choose your city.")); return; }
    if (!place) { setError(new Error("Share your location to register.")); return; }
    if (!photo) { setError(new Error("Take your live photo.")); return; }
    setBusy(true);
    try {
      await api.request("/reclaim/public/register", "POST", {...v, phone, city_id: v.city_id || null, phone_token: token, location: place, email: email.trim() || null, accept_terms: terms, notify_whatsapp: whatsapp});
      sessionStorage.removeItem(PHONE_TOKEN);   // signed in now, on this phone
      try { await uploadLivePhoto(photo); } catch { router.replace("/reclaim-portal/photo"); return; }   // the account exists; ask for the photo again there
      router.replace(offer ? "/reclaim-portal/offer" : "/reclaim-portal");
    } catch (x) { setError(x); setBusy(false); }
  }
  if (closed) return <PublicFrame><h1>Create a SevaSutra account</h1><p className="rcl-note">SevaSutra is not taking registrations at the moment. Please check again soon.</p></PublicFrame>;
  if (noPhone) return <PublicFrame><h1>Create a SevaSutra account</h1><p>First confirm your mobile number. You will use it to sign in.</p><div><Link className="button-primary" href="/reclaim-login">Enter my mobile number</Link></div></PublicFrame>;
  if (!options || !phone) return <PublicFrame><Problem error={error}/>{!error && <p>Loading…</p>}</PublicFrame>;
  return <PublicFrame><h1>Create a SevaSutra account</h1><p className="muted">One account to ask for services, and to offer your own if you wish.</p>
    <form method="post" className="rcl-form" onSubmit={e => void submit(e)}><fieldset disabled={busy} className="rcl-plain">
      <ProfileFields v={v} set={setV} cities={publicPlaces || []} phone={phone} scope="public"/>
      <fieldset className="rcl-section"><legend>Your location</legend>
        <p className="muted">SevaSutra records where you are when you register, to protect everyone from fake accounts. Only SevaSutra staff see it.</p>
        {place ? <p className="rcl-located" role="status"><MapPin aria-hidden="true"/>Location shared{place.accuracy ? ` (within about ${place.accuracy} m)` : ""}. <button type="button" className="rcl-link" onClick={locate}>Share again</button></p>
          : <div><button type="button" className="button-secondary" onClick={locate} disabled={locating}><MapPin aria-hidden="true"/>{locating ? "Finding you…" : "Share my location"}</button></div>}
        {placeError && <div role="alert" className="error-box"><p>{placeError}</p>{placeError === DENIED && canOpenSettings() && <button type="button" className="button-secondary" onClick={openAppSettings}>Open settings</button>}</div>}</fieldset>
      <fieldset className="rcl-section"><legend>Email <span className="muted">(optional)</span></legend><div className="rcl-fields">
        <label className="rcl-wide">Email for updates<input type="email" maxLength={254} autoComplete="email" value={email} onChange={e => setEmail(e.target.value)}/><small>We email you about responses and your requests. You can add it later.</small></label>
      </div></fieldset>
      <fieldset className="rcl-section"><legend>Your live photo</legend>
        <p className="muted">Like a bank, SevaSutra checks that every account belongs to a real person. Take a photo of your face now with your camera; providers and SevaSutra staff use it to recognise you.</p>
        <LivePhoto onChange={setPhoto}/></fieldset>
      <section className="rcl-section"><label className="rcl-check"><input type="checkbox" checked={whatsapp} onChange={e => setWhatsapp(e.target.checked)}/>
        <span><strong>Send me updates on WhatsApp too</strong><small>New requests, responses and choices, on {phone}. You can change this later.</small></span></label></section>
      <section className="rcl-section"><label className="rcl-check"><input type="checkbox" checked={offer} onChange={e => setOffer(e.target.checked)}/>
        <span><strong>I also want to offer my services</strong><small>For priests, helpers and businesses. After creating your account you choose your services and cities and upload your PAN and ID; SevaSutra checks them.</small></span></label></section>
      <section className="rcl-section"><label className="rcl-check"><input type="checkbox" required checked={terms} onChange={e => setTerms(e.target.checked)}/>
        <span>I will ask only for services I have the right to ask for, share only documents I may share, and follow SevaSutra&apos;s safety rules for each service.
          I agree that SevaSutra keeps my live photo, encrypted, and my registration location to confirm who I am, and shows them only to SevaSutra staff.</span></label></section>
      <Problem error={error}/>
      <div className="form-actions"><button className="button-primary" disabled={!photo || !place}>{busy ? "Creating…" : "Create account"}</button></div>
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
  if (!invite) return <PublicFrame><h1>Join a SevaSutra team</h1><Problem error={error}/>{!error && <p>Checking your invitation…</p>}</PublicFrame>;
  return <PublicFrame><h1>Join {invite.business} on SevaSutra</h1><p className="muted">You were invited as a team member. Set your password to accept.</p>
    <form method="post" className="rcl-form rcl-card" onSubmit={e => void submit(e)}><fieldset disabled={busy} className="rcl-plain">
      <label>Email<input value={invite.email} readOnly autoComplete="username"/></label>
      <label>Your full name<input required minLength={2} maxLength={150} autoComplete="name" value={name} onChange={e => setName(e.target.value)}/></label>
      <label>Password<input type="password" required minLength={invite.password_min_length} maxLength={128} autoComplete="new-password" value={password} onChange={e => setPassword(e.target.value)}/><small>{invite.password_rule}</small></label>
      <label>Password again<input type="password" required minLength={invite.password_min_length} maxLength={128} autoComplete="new-password" value={again} onChange={e => setAgain(e.target.value)}/></label>
      <Problem error={error}/><div className="form-actions"><button className="button-primary">{busy ? "Joining…" : "Join the team"}</button></div>
    </fieldset></form></PublicFrame>;
}

type Doc = {id: string; kind: "selfie" | "pan" | "id_proof" | "qualification" | "police" | "other"; filename: string; content_type: string; size: number; created_at: string};
type Account = Profile & {notify_email: boolean; notify_whatsapp: boolean; subscription_needed: boolean; requested_service_ids: string[]; requested_services: string[]; id: string; code: string; status: string; provider_status: string; email: string; city: string; services: string[]; work_cities: string[]; service_ids: string[];
  city_ids: string[]; experience: string; qualification: string; pan_last4: string; subscribed_until: string | null; version: number; documents: Doc[]; can_apply: boolean;
  about: string; languages: string[]; qualification_checked_at: string | null; police_checked_at: string | null};
const useAccount = () => {
  const [a, setA] = useState<Account | null>(null); const [error, setError] = useState<unknown>(null);
  const load = useCallback(() => api.request<Account>("/reclaim/portal/business").then(x => { setA(x); setError(null); }).catch(setError), []);
  useEffect(() => { void load(); }, [load]);
  return {a, setA, error, setError, load};
};

export function ReclaimAccount() { return <PortalFrame><AccountPage/></PortalFrame>; }

function AccountPage() {
  const {me, reload} = usePortal(); const places = usePlaces() || []; const {a, setA, error, setError, load} = useAccount();
  const [edit, setEdit] = useState<Profile | null>(null); const [notice, setNotice] = useState(""); const [busy, setBusy] = useState(false);
  if (me.account.role !== "owner") return <><h1>Account</h1><p className="muted">You are a team member of {me.account.name}. The account owner manages its details.</p><section className="rcl-card"><ThemePicker/></section></>;
  if (!a) return <><h1>Account</h1><Problem error={error}/></>;
  async function save(e: FormEvent) {
    e.preventDefault(); if (!edit || !a) return; setError(null); setNotice("");
    if (edit.country === "IN" && !edit.city_id) { setError(new Error("Choose your city.")); return; }
    setBusy(true);
    try { setA(await api.request<Account>("/reclaim/portal/business", "PUT", {...edit, city_id: edit.city_id || null, version: a.version})); setEdit(null); setNotice("Saved."); await reload(); }
    catch (x) { setError(x); } finally { setBusy(false); }
  }
  return <><h1>Account</h1><StatusBanner me={me}/>{notice && <p role="status" className="success-notice">{notice}</p>}<Problem error={error}/>
    {edit ? <form method="post" className="rcl-form" onSubmit={e => void save(e)}><fieldset disabled={busy} className="rcl-plain">
        <ProfileFields v={edit} set={setEdit} cities={places} locked/>
        {a.provider_status === "approved" && edit.holder === "business" && <p className="rcl-note">Changing the GSTIN or registered name sends your provider approval back for checking.</p>}
        <div className="form-actions"><button className="button-primary">{busy ? "Saving…" : "Save"}</button><button type="button" className="button-secondary" onClick={() => setEdit(null)}>Cancel</button></div></fieldset></form>
      : <section className="rcl-card"><dl className="rcl-facts">
          {([["Account", `${a.code} · ${a.holder === "business" ? "Business" : "Person"}`], [a.holder === "business" ? "Registered name" : "Name", a.legal_name],
            ...(a.holder === "business" ? [["Trading name", a.trade_name || "—"], ["GSTIN", a.gstin], ["Contact", a.contact_name]] : []),
            ["Mobile", a.phone], ["Sign-in email", a.email], ["Address", [a.address, a.pincode].filter(Boolean).join(", ")], ["City", a.city_id ? a.city : `${a.city_name}, ${countryName(a.country)}`]] as [string, string][]).map(([k, x]) => <div key={k}><dt>{k}</dt><dd>{x}</dd></div>)}</dl>
          <div><button type="button" className="button-secondary" onClick={() => setEdit({holder: a.holder, legal_name: a.legal_name, trade_name: a.trade_name, gstin: a.gstin, contact_name: a.contact_name,
            phone: a.phone, address: a.address, pincode: a.pincode, country: a.country, city_id: a.city_id || "", city_name: a.city_name})}>Change details</button></div></section>}
    <NotificationsCard a={a} onSaved={x => { setA(x); setNotice("Notification choices saved."); }}/>
    <section className="rcl-card"><h2>Offering services</h2>
      {a.provider_status === "approved" ? <OfferingCard a={a} onSaved={x => { setA(x); setNotice(""); }}/>
        : a.provider_status === "pending" ? <p>SevaSutra is checking your application.</p>
        : <><p className="muted">Priests, helpers and businesses can offer services after SevaSutra checks their PAN and documents.</p><div><Link className="button-primary" href="/reclaim-portal/offer">{a.provider_status === "none" ? "Apply to offer services" : "Update my application"}</Link></div></>}</section>
    {a.provider_status !== "none" && <ProfileCard a={a} onSaved={() => { void load(); setNotice("Profile saved."); }}/>}
    {a.provider_status === "approved" && <SuggestBox mine={a.city_ids} addListed={async f => {
      const r = await api.request<Account>("/reclaim/portal/offer", "PUT", {service_ids: [...a.service_ids, ...a.requested_service_ids], city_ids: [...a.city_ids, f.listed_id], version: a.version});
      setA(r); return `Added ${f.listed_name} to the places you serve.`; }}/>}
    <section className="rcl-card"><ThemePicker/></section></>;
}

/** An approved provider's services and cities, and changing them. */
function OfferingCard({a, onSaved}: {a: Account; onSaved: (a: Account) => void}) {
  const {me} = usePortal(); const places = usePlaces() || [];
  const [v, setV] = useState<{service_ids: string[]; city_ids: string[]} | null>(null); const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false); const [saved, setSaved] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const groups = Object.entries(me.categories).map(([key, label]) => [label, me.services.filter(x => x.category === key)] as const).filter(([, list]) => list.length);
  const approvedGroups = new Set(me.services.filter(x => a.service_ids.includes(x.id)).map(x => x.category));
  const later = v ? me.services.filter(x => v.service_ids.includes(x.id) && !a.service_ids.includes(x.id) && !approvedGroups.has(x.category)) : [];
  const needsProof = later.some(x => RITUAL.includes(x.category)) && !a.documents.some(d => d.kind === "qualification");
  const hasPolice = a.documents.some(d => d.kind === "police");
  const needsPolice = later.some(x => x.category === "family") && !hasPolice;
  const family = me.services.some(x => a.service_ids.includes(x.id) && x.category === "family");
  const proofKind = useRef<"qualification" | "police">("qualification");
  const pick = (kind: "qualification" | "police") => { proofKind.current = kind; input.current?.click(); };
  async function proof(file: File) {
    setBusy(true); setError(null); const form = new FormData(); form.append("file", file);
    try { const r = await fetch(`/api/reclaim/portal/documents?kind=${proofKind.current}`, {method: "POST", body: form}); if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error?.message || "The document could not be uploaded.");
      onSaved(await api.request<Account>("/reclaim/portal/business")); }
    catch (x) { setError(x); } finally { setBusy(false); if (input.current) input.current.value = ""; }
  }
  async function save(e: FormEvent) {
    e.preventDefault(); if (!v) return; setBusy(true); setError(null);
    try { const r = await api.request<Account>("/reclaim/portal/offer", "PUT", {...v, version: a.version}); onSaved(r); setV(null);
      setSaved(r.requested_services.length ? `Saved. ${r.requested_services.join(", ")} will be added once SevaSutra checks it.` : "Saved."); }
    catch (x) { setError(x); } finally { setBusy(false); }
  }
  if (!v) return <>{saved && <p role="status" className="success-notice">{saved}</p>}
    <p>You offer: <strong>{a.services.join(", ")}</strong>, in {placesText(places, a.city_ids)}.</p>
    {a.requested_services.length > 0 && <p className="rcl-note">Waiting for SevaSutra to check: {a.requested_services.join(", ")}.</p>}
    {family && !a.police_checked_at && <div className="rcl-note"><span>{hasPolice ? "SevaSutra is checking your police verification. Family care requests are shown to you once it is checked."
        : "Family care requests are shown to you only after SevaSutra checks your police verification. Upload the certificate from your police station, or from the citizen portal of your state police."}</span>
      {!hasPolice && <button type="button" className="button-secondary" disabled={busy} onClick={() => pick("police")}><Upload aria-hidden="true"/>Upload police verification</button>}</div>}
    <input ref={input} type="file" hidden accept="application/pdf,image/*,.heic,.heif" aria-label="Choose a document" onChange={e => { const f = e.target.files?.[0]; if (f) void proof(f); }}/>
    <Problem error={error}/>
    {a.subscribed_until ? <p className="muted">Subscription paid until {day(a.subscribed_until)}.</p>
      : a.subscription_needed ? <p className="muted">No active subscription: requests for subscription services (poojas, rites) are not shown to you.</p> : null}
    <div className="rcl-row"><button type="button" className="button-primary" onClick={() => { setSaved(""); setV({service_ids: [...a.service_ids, ...a.requested_service_ids], city_ids: a.city_ids}); }}>Change services and places</button>
      <Link className="button-secondary" href="/reclaim-portal/work">Open work</Link><Link className="button-secondary" href="/reclaim-portal/team">Team</Link></div></>;
  return <form method="post" className="rcl-plain" onSubmit={e => void save(e)}><fieldset disabled={busy} className="rcl-plain">
    <p className="muted">Requests you have already responded to, or been chosen for, stay with you whatever you change. Removing a service or place, adding a place, or adding a service in a group you already offer takes effect at once. A service in a new group is added after SevaSutra checks it; everything else keeps working meanwhile.</p>
    {groups.map(([label, list]) => <div key={label} className="rcl-choices" role="group" aria-label={label}><p className="rcl-legend">{label}</p>{list.map(x =>
      <label key={x.id} className="rcl-choice"><input type="checkbox" checked={v.service_ids.includes(x.id)} onChange={() => setV({...v, service_ids: toggle(v.service_ids, x.id)})}/>
        <span><strong>{x.name}</strong><small>{a.service_ids.includes(x.id) ? "You offer this" : v.service_ids.includes(x.id) && !approvedGroups.has(x.category) ? "Will be added after SevaSutra checks it" : x.description}</small></span></label>)}</div>)}
    <PlacesPicker label="Places you serve" places={places} value={v.city_ids} onChange={x => setV({...v, city_ids: x})} footer={suggestLink} areas="portal"/>
    {needsProof && <div className="rcl-note"><span>Priest services need proof of your training (a certificate, or a letter from the temple or pathshala).</span>
      <button type="button" className="button-secondary" onClick={() => pick("qualification")}><Upload aria-hidden="true"/>Upload proof</button></div>}
    {needsPolice && <div className="rcl-note"><span>Family care needs a police verification certificate (from your police station, or the citizen portal of your state police). SevaSutra checks it before you see family care requests.</span>
      <button type="button" className="button-secondary" onClick={() => pick("police")}><Upload aria-hidden="true"/>Upload police verification</button></div>}
    <input ref={input} type="file" hidden accept="application/pdf,image/*,.heic,.heif" aria-label="Choose a document" onChange={e => { const f = e.target.files?.[0]; if (f) void proof(f); }}/>
    <Problem error={error}/>
    <div className="form-actions"><button className="button-primary" disabled={!v.service_ids.length || !v.city_ids.length || needsProof || needsPolice}>{busy ? "Saving…" : "Save"}</button><button type="button" className="button-secondary" onClick={() => setV(null)}>Cancel</button></div>
  </fieldset></form>;
}

export function ReclaimOffer() { return <PortalFrame><OfferPage/></PortalFrame>; }

const DOC_LABEL: Record<Doc["kind"], string> = {selfie: "Live photo", pan: "PAN card", id_proof: "Photo ID", qualification: "Qualification proof", police: "Police verification", other: "Other document"};

function OfferPage() {
  const {me, reload} = usePortal(); const places = usePlaces() || []; const {a, error, setError, load} = useAccount();
  type Offer = {pan: string; service_ids: string[]; city_ids: string[]; experience: string; qualification: string};
  const [edits, setV] = useState<Offer | null>(null);   // the form starts from what the account already holds
  // the native place is ticked to start with; the provider can untick it
  const v: Offer | null = edits ?? (a ? {pan: "", service_ids: a.service_ids || [], city_ids: a.city_ids?.length ? a.city_ids : a.city_id ? [a.city_id] : [], experience: a.experience, qualification: a.qualification} : null);
  const [pendingService, setPendingService] = useState(false);
  const [viewing, setViewing] = useState<Viewable | null>(null);
  const [busy, setBusy] = useState(false); const [notice, setNotice] = useState(""); const fileFor = useRef<Doc["kind"]>("pan"); const input = useRef<HTMLInputElement>(null);
  if (me.account.role !== "owner") return <><h1>Offer services</h1><p className="muted">The account owner applies to offer services.</p></>;
  if (!a || !v) return <><h1>Offer services</h1><Problem error={error}/></>;
  const ritual = me.services.some(s => v.service_ids.includes(s.id) && RITUAL.includes(s.category));
  const family = me.services.some(s => v.service_ids.includes(s.id) && s.category === "family");
  const needed: Doc["kind"][] = ["pan", ...(a.holder === "individual" ? ["id_proof" as const] : []), ...(ritual ? ["qualification" as const] : []), ...(family ? ["police" as const] : [])];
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
    if ((!v.service_ids.length && !pendingService) || !v.city_ids.length) { setError(new Error("Choose at least one service (or suggest your own) and the places you serve.")); return; }
    setBusy(true);
    try { await api.request("/reclaim/portal/provider", "PUT", {...v, version: a.version}); await Promise.all([load(), reload()]); setNotice("Application sent. SevaSutra will check it and let you know."); }
    catch (x) { setError(x); } finally { setBusy(false); }
  }
  if (!a.can_apply) return <><h1>Offer services</h1>{notice && <p role="status" className="success-notice">{notice}</p>}<StatusBanner me={me}/>{a.provider_status === "approved" ? <p>You are approved. <Link href="/reclaim-portal/work">Open work</Link>.</p> : <p className="muted">SevaSutra is checking your application. You will be able to change it if SevaSutra asks.</p>}</>;
  return <><h1>Offer your services</h1><StatusBanner me={me}/>{notice && <p role="status" className="success-notice">{notice}</p>}
    <p className="muted">SevaSutra checks every provider before they can respond to requests. Your PAN and documents are kept encrypted and seen only by SevaSutra staff.</p>
    <form method="post" className="rcl-form" onSubmit={e => void submit(e)}><fieldset disabled={busy} className="rcl-plain">
      <fieldset className="rcl-section"><legend>What you offer</legend>
        {groups.map(([label, list]) => <div key={label} className="rcl-choices" role="group" aria-label={label}><p className="rcl-legend">{label}</p>{list.map(s =>
          <label key={s.id} className="rcl-choice"><input type="checkbox" checked={v.service_ids.includes(s.id)} onChange={() => setV({...v, service_ids: toggle(v.service_ids, s.id)})}/><span><strong>{s.name}</strong><small>{s.description}</small></span></label>)}</div>)}
        <p className="muted">Can&apos;t find your service? <a href="#suggest">Suggest it</a>; SevaSutra adds it to the list once checked.</p>
        {a.city_id && <div className="rcl-fixed"><span>Native place</span><strong>{placesText(places, [a.city_id])}</strong><small>From your account details.</small></div>}
        <PlacesPicker label="Places you serve" places={places} value={v.city_ids} onChange={x => setV({...v, city_ids: x})} footer={suggestLink} areas="portal"/>
        <label>Your experience<textarea required rows={3} minLength={20} maxLength={2000} value={v.experience} onChange={e => setV({...v, experience: e.target.value})}/><small>What similar work you have done, and for how long.</small></label>
        {ritual && <label>Your training as a priest<textarea required rows={3} minLength={20} maxLength={2000} value={v.qualification} onChange={e => setV({...v, qualification: e.target.value})}/><small>Where you trained (pathshala, guru), and the temples or families you serve.</small></label>}
      </fieldset>
      <fieldset className="rcl-section"><legend>PAN and documents</legend>
        <label>PAN<input required minLength={10} maxLength={10} pattern="[A-Za-z]{5}[0-9]{4}[A-Za-z]" className="rcl-mono" autoComplete="off" value={v.pan} onChange={e => setV({...v, pan: e.target.value.toUpperCase()})}/>
          <small>{a.pan_last4 ? `Already given: ending ${a.pan_last4}. Enter it again to send the application.` : a.holder === "business" ? "The business's PAN." : "Your own PAN."}</small></label>
        <p className="rcl-docs-photo">{a.documents.some(d => d.kind === "selfie") ? <>Live photo: taken. <Link href="/reclaim-portal/photo">Retake</Link></> : <>Live photo: <Link href="/reclaim-portal/photo">take it now</Link> (needed).</>}</p>
        <ul className="rcl-docs">{needed.concat(["other"]).map(kind => {
          const have = a.documents.filter(d => d.kind === kind);
          return <li key={kind}><div><strong>{DOC_LABEL[kind]}</strong>{kind !== "other" && <small>{have.length ? "" : "Needed"}</small>}
            {have.map(d => <span key={d.id} className="rcl-doc"><FileText aria-hidden="true"/><button type="button" className="button-text" onClick={() => setViewing({url: `/api/reclaim/portal/documents/${d.id}`, title: DOC_LABEL[d.kind], filename: d.filename})}>{d.filename}</button><button type="button" className="button-text danger" aria-label={`Remove ${d.filename}`} onClick={() => void removeDoc(d.id)}><Trash2 aria-hidden="true"/></button></span>)}</div>
            <button type="button" className="button-secondary" onClick={() => { fileFor.current = kind; input.current?.click(); }}><Upload aria-hidden="true"/>Upload</button></li>;
        })}</ul>
        <input ref={input} type="file" hidden accept="application/pdf,image/*,.heic,.heif" aria-label="Choose a document" onChange={e => { const f = e.target.files?.[0]; if (f) void sendFile(f); }}/>
        {viewing && <DocumentViewer doc={viewing} onClose={() => setViewing(null)}/>}
        {family && <small className="muted">Family care: upload your police verification certificate, from your police station or the citizen portal of your state police. SevaSutra checks it before you can see family care requests.</small>}
        <small className="muted">PDF or a photo (JPEG, PNG, HEIC, GIF, WebP), up to 5 MB each. On a phone you can take a photo or choose a file.</small>
      </fieldset>
      <Problem error={error}/>
      <div className="form-actions"><button className="button-primary">{busy ? "Sending…" : "Send application"}</button></div>
    </fieldset></form>
    <SuggestBox onChange={items => setPendingService(items.some(x => x.kind === "service" && x.status === "pending"))} mine={v.city_ids}
      addListed={async f => { setV({...v, city_ids: [...v.city_ids, f.listed_id]}); return `Added ${f.listed_name} to Places you serve above. Send the application to save it.`; }}/></>;
}

/** "Pune, Redi (Vengurla) and 3 more" */
function placesText(places: Place[], ids: string[]) {
  const chosen = places.filter(p => ids.includes(p.id)).map(placeName);
  return chosen.length > 5 ? `${chosen.slice(0, 5).join(", ")} and ${chosen.length - 5} more` : chosen.join(", ") || "no places yet";
}

const suggestLink = (close: () => void) => <p className="rcl-sheet-extra">Not in the list? <a href="#suggest" onClick={close}>Suggest a place</a>. SevaSutra checks it and adds it for everyone.</p>;

type Suggestion = {id: string; kind: "service" | "place"; name: string; status: "pending" | "approved" | "declined"; note: string; created_at: string};
const SUGGESTION_STATUS = {pending: "Waiting for SevaSutra", approved: "Added", declined: "Not added"};

/** Suggest a service or a place that is not listed. Staff approve it for everyone; it also goes into your own list. */
function SuggestBox({onChange, mine, addListed}: {onChange?: (items: Suggestion[]) => void; mine: string[];
    addListed: (f: Found & {listed_id: string}) => Promise<string>}) {   // adds a place found on the map that is listed already; says what happened
  const {me, reload} = usePortal(); const places = usePlaces() || [];
  const [items, setItems] = useState<Suggestion[]>([]); const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false); const [done, setDone] = useState("");
  const [service, setService] = useState({name: "", category: "temple", description: ""});
  const blank = {name: "", kind: "area", near_id: "", note: "", latitude: null as number | null, longitude: null as number | null, map_ref: ""};
  const [place, setPlace] = useState(blank); const [found, setFound] = useState<Found | null>(null); const [typed, setTyped] = useState(false);
  const pickFound = (f: Found | null) => { setFound(f); setDone("");
    setPlace(f ? {...place, name: f.name, kind: f.kind, near_id: f.near_id || place.near_id, latitude: f.latitude, longitude: f.longitude, map_ref: f.map_ref}
      : {...place, name: "", latitude: null, longitude: null, map_ref: ""}); };
  async function listed(f: Found) {
    setError(null); setDone("");
    if (!f.listed_id) return;
    if (mine.includes(f.listed_id)) { setDone(`${f.listed_name} is already one of your places.`); return; }
    setBusy(true);
    try { setDone(await addListed({...f, listed_id: f.listed_id})); } catch (x) { setError(x); } finally { setBusy(false); }
  }
  const show = useCallback((x: {items: Suggestion[]}) => { setItems(x.items); onChange?.(x.items); }, [onChange]);
  useEffect(() => { void api.request<{items: Suggestion[]}>("/reclaim/portal/suggestions").then(show).catch(setError); }, [show]);
  async function send(e: FormEvent, kind: "service" | "place") {
    e.preventDefault(); setError(null); setDone("");
    if (kind === "place" && !place.latitude && !typed) { setError(new Error("Find the place on the map first, or choose to type it in.")); return; }
    if (kind === "place" && !place.near_id) { setError(new Error("Choose the listed town it is in or near.")); return; }
    setBusy(true);
    try { show(await api.request<{items: Suggestion[]}>(`/reclaim/portal/suggestions/${kind}`, "POST", kind === "service" ? service : place));
      setDone(`Sent. SevaSutra will check “${kind === "service" ? service.name : place.name}”.`);
      if (kind === "service") setService({name: "", category: service.category, description: ""}); else { setPlace({...blank, near_id: place.near_id}); setFound(null); }
      await reload(); }
    catch (x) { setError(x); } finally { setBusy(false); }
  }
  return <section className="rcl-card" id="suggest"><h2>Missing a service or a place?</h2>
    <p className="muted">Suggest it. SevaSutra checks it and adds it to the list for every provider, and to yours.</p>
    {done && <p role="status" className="success-notice">{done}</p>}<Problem error={error}/>
    <div className="rcl-fields">
      <form method="post" className="rcl-plain" onSubmit={e => void send(e, "service")}><fieldset disabled={busy} className="rcl-plain"><p className="rcl-legend">A service</p>
        <label>Name of the service<input required minLength={3} maxLength={120} value={service.name} onChange={e => setService({...service, name: e.target.value})} placeholder="e.g. Sateri devi oti bharane"/></label>
        <div className="rcl-field"><ChoicePicker label="Group" title="Which group is it in?" value={service.category} onChange={x => setService({...service, category: x})} choices={groupChoices(me.categories)}/></div>
        <label>What it is<textarea required rows={2} minLength={20} maxLength={1000} value={service.description} onChange={e => setService({...service, description: e.target.value})}/><small>What you do, where, and what the family receives.</small></label>
        <div><button className="button-secondary">Suggest service</button></div></fieldset></form>
      <form method="post" className="rcl-plain" onSubmit={e => void send(e, "place")}><fieldset disabled={busy} className="rcl-plain"><p className="rcl-legend">A place</p>
        {!typed && <PlaceFinder picked={found} onPick={pickFound} onOff={() => setTyped(true)} onListed={f => void listed(f)} mine={mine}/>}
        {found && place.latitude !== null && place.longitude !== null && <MapPreview lat={place.latitude} lng={place.longitude} name={place.name}/>}
        {(found || typed) && <>
          <label>Name of the village, area or temple<input required minLength={2} maxLength={120} value={place.name} onChange={e => setPlace({...place, name: e.target.value})} placeholder="e.g. Mochemad"/>
            {found && <small>As it is on the map. Correct the spelling only if people locally write it differently.</small>}</label>
          <div className="rcl-field"><ChoicePicker label="What is it?" value={place.kind} onChange={x => setPlace({...place, kind: x})}
            choices={[{value: "area", label: "Village, area or temple", text: "Part of a town, or near one"}, {value: "town", label: "Town", text: "A town of its own"}]}/></div>
          <div className="rcl-field"><CityPicker cities={places.filter(c => c.kind !== "area")} value={place.near_id} onChange={x => setPlace({...place, near_id: x})} label="The town it is in or near" title="Which town is it in or near?"/></div>
          <label>Note for SevaSutra <span className="muted">(optional)</span><input maxLength={300} value={place.note} onChange={e => setPlace({...place, note: e.target.value})} placeholder="e.g. Sateri temple, 5 km south of Vengurla"/></label></>}
        <p className="rcl-finder-switch">{typed
          ? <button type="button" className="button-text" onClick={() => { setTyped(false); setPlace({...blank, near_id: place.near_id}); }}>Find it on the map instead</button>
          : <button type="button" className="button-text" onClick={() => { setTyped(true); setFound(null); setPlace({...place, latitude: null, longitude: null, map_ref: ""}); }}>Can&apos;t find it on the map? Type it in</button>}</p>
        {(found || typed) && <div><button className="button-secondary">Suggest place</button></div>}</fieldset></form>
    </div>
    {items.length > 0 && <><p className="rcl-legend">Your suggestions</p><ul className="rcl-list">{items.map(x => <li key={x.id}><strong>{x.name}</strong> <span className="muted">· {x.kind === "service" ? "Service" : "Place"} · {SUGGESTION_STATUS[x.status]}</span>
      {x.status === "declined" && x.note && <small> — {x.note}</small>}</li>)}</ul></>}
  </section>;
}

/** What requesters see on a provider's profile, and changing it. */
function ProfileCard({a, onSaved}: {a: Account; onSaved: () => void}) {
  const {me} = usePortal();
  const [v, setV] = useState<{about: string; languages: string; experience: string; qualification: string} | null>(null);
  const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false);
  const ritual = me.services.some(s => a.service_ids.includes(s.id) && RITUAL.includes(s.category));
  async function save(e: FormEvent) {
    e.preventDefault(); if (!v) return; setBusy(true); setError(null);
    try { await api.request("/reclaim/portal/profile", "PUT", {...v, languages: v.languages.split(",").map(x => x.trim()).filter(Boolean), version: a.version}); setV(null); onSaved(); }
    catch (x) { setError(x); } finally { setBusy(false); }
  }
  return <section className="rcl-card"><h2>Your profile</h2>
    <p className="muted">Requesters see it once you respond to their request: your name, live photo, native place, the places you serve, services, experience, qualification, ratings and reviews. Never your phone, address, PAN or documents.</p>
    {!v ? <><dl className="rcl-facts">{([["About you", a.about || "—"], ["Languages", (a.languages || []).join(", ") || "—"], ["Experience", a.experience || "—"],
        [ritual ? "Training as a priest" : "Qualification", a.qualification || "—"]] as [string, string][]).map(([k, x]) => <div key={k}><dt>{k}</dt><dd>{x}</dd></div>)}</dl>
      {a.qualification && (a.qualification_checked_at ? <p><span className="rcl-badge-ok"><Check aria-hidden="true"/>Qualification checked by SevaSutra</span></p> : <p><span className="rcl-badge-wait">Qualification changed: waiting for SevaSutra to check it</span></p>)}
      <div className="rcl-row"><button type="button" className="button-secondary" onClick={() => setV({about: a.about, languages: (a.languages || []).join(", "), experience: a.experience, qualification: a.qualification})}>Update profile</button>
        <Link className="button-secondary" href={`/reclaim-portal/providers/${a.id}`}>See it as requesters do</Link></div></>
    : <form method="post" className="rcl-plain" onSubmit={e => void save(e)}><fieldset disabled={busy} className="rcl-plain">
        <label>About you<textarea rows={3} maxLength={1000} value={v.about} onChange={e => setV({...v, about: e.target.value})}/><small>A short introduction for families. No phone numbers or links.</small></label>
        <label>Languages<input maxLength={200} value={v.languages} onChange={e => setV({...v, languages: e.target.value})} placeholder="Marathi, Konkani, Hindi"/><small>Separate them with commas.</small></label>
        <label>Experience<textarea required rows={3} minLength={20} maxLength={2000} value={v.experience} onChange={e => setV({...v, experience: e.target.value})}/></label>
        <label>{ritual ? "Your training as a priest" : "Qualification"}<textarea rows={3} required={ritual} minLength={ritual ? 20 : 0} maxLength={2000} value={v.qualification} onChange={e => setV({...v, qualification: e.target.value})}/>
          <small>If you change it, SevaSutra checks it again against your proof.</small></label>
        <Problem error={error}/>
        <div className="form-actions"><button className="button-primary">{busy ? "Saving…" : "Save profile"}</button><button type="button" className="button-secondary" onClick={() => setV(null)}>Cancel</button></div></fieldset></form>}
  </section>;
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

export function ReclaimPhoto() { return <PortalFrame><PhotoPage/></PortalFrame>; }

/** Taking (or retaking, before approval) the account's live photo. */
function PhotoPage() {
  const {me, reload} = usePortal(); const router = useRouter(); const [photo, setPhoto] = useState<Blob | null>(null); const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false);
  async function save() {
    if (!photo) return; setBusy(true); setError(null);
    try { await uploadLivePhoto(photo); await reload(); router.replace("/reclaim-portal"); } catch (x) { setError(x); setBusy(false); }
  }
  if (me.account.role !== "owner") return <><h1>Live photo</h1><p className="muted">The account owner takes the live photo.</p></>;
  return <><h1>{me.has_photo ? "Retake your live photo" : "Take your live photo"}</h1>
    <p className="muted">Like a bank, SevaSutra checks that every account belongs to a real person. Your photo is kept encrypted and shown only to SevaSutra staff.</p>
    <section className="rcl-card"><LivePhoto onChange={setPhoto}/><Problem error={error}/>
      <div className="form-actions"><button type="button" className="button-primary" disabled={!photo || busy} onClick={() => void save()}>{busy ? "Saving…" : "Use this photo"}</button></div></section></>;
}

/** How the account hears about new requests, responses and choices. */
function NotificationsCard({a, onSaved}: {a: Account; onSaved: (a: Account) => void}) {
  const [v, setV] = useState({email: a.notify_email, whatsapp: a.notify_whatsapp}); const [busy, setBusy] = useState(false); const [error, setError] = useState<unknown>(null);
  const changed = v.email !== a.notify_email || v.whatsapp !== a.notify_whatsapp;
  async function save() {
    setBusy(true); setError(null);
    try { onSaved(await api.request<Account>("/reclaim/portal/notifications", "PUT", v)); } catch (x) { setError(x); } finally { setBusy(false); }
  }
  return <section className="rcl-card"><h2>Notifications</h2><p className="muted">We tell you about new requests for your services, responses to your requests, and when a provider is chosen.</p>
    <label className="rcl-check"><input type="checkbox" checked={v.email} onChange={e => setV({...v, email: e.target.checked})}/><span><strong>Email</strong><small>To {a.email}{a.provider_status === "approved" ? " and your team members" : ""}.</small></span></label>
    <label className="rcl-check"><input type="checkbox" checked={v.whatsapp} onChange={e => setV({...v, whatsapp: e.target.checked})}/><span><strong>WhatsApp</strong><small>To {a.phone}.</small></span></label>
    <Problem error={error}/>
    {changed && <div className="form-actions"><button type="button" className="button-primary" disabled={busy} onClick={() => void save()}>{busy ? "Saving…" : "Save notification choices"}</button></div>}</section>;
}
