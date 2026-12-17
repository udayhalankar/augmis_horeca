"use client";
/* RECLAIM › Accounts (staff): people and businesses. Check applications to offer services (PAN, documents, GST),
   approve, return or reject them; suspend or reinstate accounts; record provider subscriptions; make password links. */
import {useCallback, useEffect, useState, type FormEvent} from "react";
import Link from "next/link";
import {useParams} from "next/navigation";
import {ArrowLeft, Copy, ExternalLink, Eye, FileText, Search, TriangleAlert} from "lucide-react";
import {api} from "@/lib/api";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {DocumentViewer, type Viewable} from "./document-viewer";
import {countryName} from "./live-photo";
import {ChoicePicker} from "./pickers";
import {RatingLine, ReviewItem, type Rating, type Review} from "./profile";
import "./reclaim.css";

type Tab = "pending" | "returned" | "approved" | "rejected" | "suspended" | "all";
type Provider = "none" | "pending" | "returned" | "approved" | "rejected";
type Row = {id: string; code: string; holder: "individual" | "business"; status: "active" | "suspended"; provider_status: Provider; legal_name: string; trade_name: string; gstin: string; submitted_at: string; city: string};
type List = {items: Row[]; total: number; page: number; page_size: number; counts: Record<Tab, number>};
const TABS: [Tab, string][] = [["pending", "Applications to check"], ["returned", "Returned"], ["approved", "Approved providers"], ["rejected", "Rejected"], ["suspended", "Suspended"], ["all", "All accounts"]];
const PROVIDER: Record<Provider, string> = {none: "Asks only", pending: "Application to check", returned: "Application returned", approved: "Approved provider", rejected: "Application rejected"};
const HOLDER = {individual: "Person", business: "Business"};
const date = (x?: string | null) => x ? new Date(x).toLocaleString("en-IN", {day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit"}) : "—";
const shortDate = (x?: string | null) => x ? new Date(`${x}T00:00:00`).toLocaleDateString("en-IN", {day: "numeric", month: "short", year: "numeric"}) : "—";
const Pill = ({r}: {r: Pick<Row, "status" | "provider_status">}) => r.status === "suspended" ? <span className="rcl-pill is-bad">Suspended</span>
  : <span className={`rcl-pill ${r.provider_status === "approved" ? "is-on" : r.provider_status === "pending" ? "is-wait" : ""}`}>{PROVIDER[r.provider_status]}</span>;

export function ReclaimRegistrations() {
  const [tab, setTab] = useState<Tab>("pending"); const [holder, setHolder] = useState(""); const [q, setQ] = useState(""); const [search, setSearch] = useState(""); const [page, setPage] = useState(1);
  const [data, setData] = useState<List | null>(null); const [error, setError] = useState<unknown>(null);
  useEffect(() => { let live = true;
    void api.request<List>(`/reclaim/admin/accounts?${new URLSearchParams({status: tab, holder, q: search, page: String(page)})}`).then(x => { if (live) { setData(x); setError(null); } }).catch((e: unknown) => { if (live) setError(e); });
    return () => { live = false; }; }, [tab, holder, search, page]);
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;
  return <div className="rcl">
    <div className="page-heading"><div><p className="eyebrow">SevaSutra</p><h1>Accounts</h1><p className="muted">People and businesses on SevaSutra. Anyone can ask for services at once; offering services needs an approved application.</p></div></div>
    <div className="rcl-tabs" role="tablist" aria-label="Accounts">{TABS.map(([key, label]) => <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => { setTab(key); setPage(1); }}>
      {label}<span className="rcl-count">{data?.counts[key] ?? 0}</span></button>)}</div>
    <form className="rcl-filters" role="search" onSubmit={e => { e.preventDefault(); setSearch(q.trim()); setPage(1); }}>
      <label className="rcl-search"><Search aria-hidden="true"/><span className="sr-only">Search accounts</span><input type="search" placeholder="Name, GSTIN, email, mobile or reference" value={q} onChange={e => setQ(e.target.value)}/></label>
      <ChoicePicker label="Type" hideLabel value={holder} onChange={x => { setHolder(x); setPage(1); }}
        choices={[{value: "", label: "People and businesses"}, {value: "individual", label: "People"}, {value: "business", label: "Businesses"}]}/>
      <button className="button-secondary">Search</button></form>
    <ErrorMessage error={error}/>
    <section className="rcl-card"><div className="table-scroll"><table className="rcl-table"><thead><tr><th>Name</th><th>Type</th><th>GSTIN</th><th>City</th><th>Sent</th><th>Status</th></tr></thead>
      <tbody>{data?.items.map(r => <tr key={r.id}><td><Link href={`/reclaim/accounts/${r.id}`}><strong>{r.trade_name || r.legal_name}</strong></Link><small>{r.code}{r.trade_name && ` · ${r.legal_name}`}</small></td>
        <td>{HOLDER[r.holder]}</td><td className="rcl-mono">{r.gstin || "—"}</td><td>{r.city}</td><td>{date(r.submitted_at)}</td><td><Pill r={r}/></td></tr>)}
        {data && !data.items.length && <tr><td colSpan={6} className="muted">{search ? "No accounts match this search." : tab === "pending" ? "No applications are waiting." : "No accounts here."}</td></tr>}
        {!data && !error && <tr><td colSpan={6} className="muted">Loading…</td></tr>}</tbody></table></div>
      {pages > 1 && <div className="rcl-pager"><button type="button" className="button-secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page} of {pages}</span><button type="button" className="button-secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button></div>}</section>
  </div>;
}

type GstOutcome = "verified" | "name_mismatch" | "inactive" | "not_found" | "unavailable";
const GST_OUTCOME: Record<GstOutcome, [string, string]> = {verified: ["Verified on the GST register", "is-good"], name_mismatch: ["Name does not match the GST register", "is-bad"],
  inactive: ["GSTIN not active", "is-bad"], not_found: ["GSTIN not on the GST register", "is-bad"], unavailable: ["Automatic check could not run", "is-wait"]};
type Doc = {id: string; kind: string; filename: string; content_type: string; size: number; created_at: string};
type Detail = Row & {requested_services: string[]; has_selfie: boolean; country: string; city_name: string; contact_name: string; phone: string; email: string; address: string; pincode: string; services: string[]; work_cities: string[]; experience: string; qualification: string;
  pan_last4: string; review_note: string; reviewed_at: string | null; version: number; gst_state: string; gst_state_matches: boolean; gst_confirmed_at: string | null; terms_version: string;
  terms_accepted_at: string; registered_from: {lat: string; lng: string; accuracy: number; at: string; map: string} | null; can_review: boolean; can_record_payment: boolean; gst_outcome: "" | GstOutcome; gst_auto_ready: boolean; documents: Doc[]; documents_missing: string | null;
  gst_check: {problem?: string; legal_name?: string; trade_name?: string; gst_status?: string; registered_on?: string; taxpayer_type?: string; state?: string; checked_at?: string};
  subscribed_until: string | null; subscription_fee: string; subscriptions: {id: string; starts_on: string; ends_on: string; amount: string; reference: string; status: string}[];
  members: {id: string; full_name: string; email: string; role: string; status: string}[];
  about: string; languages: string[]; qualification_checked_at: string | null; police_checked_at: string | null; needs_police: boolean; requested_needs_police: boolean; rating: Rating; reviews: (Review & {case_id: string; case_code: string})[];
  suggestions: {id: string; kind: "service" | "place"; name: string; status: string; note: string; created_at: string}[]; history: {action: string; at: string; by: string; note: string}[]};
type Action = "approve" | "return" | "reject" | "suspend" | "reinstate";
const ACTIONS: [Action, string, string][] = [["approve", "Approve the application", "They can respond to requests in their services and cities."],
  ["return", "Return the application", "They correct it and send it again. They see your reason."], ["reject", "Reject the application", "They cannot offer services. They can still ask for services."],
  ["suspend", "Suspend the account", "Nobody in the account can use SevaSutra until reinstated."], ["reinstate", "Reinstate the account", "The account can use SevaSutra again."]];
const allowed = (d: Detail, a: Action) => a === "suspend" ? d.status === "active" : a === "reinstate" ? d.status === "suspended"
  : a === "reject" ? ["pending", "returned"].includes(d.provider_status) : d.provider_status === "pending";
const HISTORY: Record<string, string> = {"account.registered": "Registered", "account.updated": "Details changed", "account.applied": "Applied to offer services", "account.decision.approve": "Application approved",
  "account.decision.return": "Application returned", "account.decision.reject": "Application rejected", "account.decision.suspend": "Account suspended", "account.decision.reinstate": "Account reinstated",
  "account.gst_checked": "GST checked automatically", "account.decision.auto_approve": "Approved automatically", "account.pan_viewed": "PAN viewed", "document.added": "Document added",
  "document.removed": "Document removed", "document.viewed": "Document opened", "subscription.recorded": "Subscription payment recorded", "member.invited": "Team member invited",
  "member.joined": "Team member joined", "account.offer_changed": "Services or cities changed", "account.decision.services_approve": "New services approved",
  "account.decision.services_decline": "New services declined", "account.police_checked": "Police verification checked", "member.removed": "Team member removed or invitation cancelled", "member.reset_link": "Password reset link created"};
const DOC_LABEL: Record<string, string> = {selfie: "Live photo", pan: "PAN card", id_proof: "Photo ID", qualification: "Qualification proof", police: "Police verification", other: "Other"};
const POLICE_TICK = "I opened the police verification certificate: it looks genuine, is recent and is in their name.";

export function ReclaimRegistration() {
  const {id} = useParams<{id: string}>(); const [d, setD] = useState<Detail | null>(null); const [error, setError] = useState<unknown>(null); const [notice, setNotice] = useState("");
  const [action, setAction] = useState<Action | "">(""); const [note, setNote] = useState(""); const [gst, setGst] = useState(false); const [police, setPolice] = useState(false); const [busy, setBusy] = useState(false);
  const [pan, setPan] = useState(""); const [months, setMonths] = useState(1); const [reference, setReference] = useState("");
  const [reset, setReset] = useState<{url: string; email: string; expires_minutes: number} | null>(null); const [viewing, setViewing] = useState<Viewable | null>(null);
  const load = useCallback(() => api.request<Detail>(`/reclaim/admin/accounts/${id}`).then(setD).catch(setError), [id]);
  useEffect(() => { void load(); }, [load]);
  async function run<T>(fn: () => Promise<T>, done?: (r: T) => void) {
    setBusy(true); setError(null); setNotice("");
    try { const r = await fn(); done?.(r); } catch (x) { setError(x); } finally { setBusy(false); }
  }
  const decide = (e: FormEvent) => { e.preventDefault(); if (!d || !action) return;
    void run(() => api.request<Detail>(`/reclaim/admin/accounts/${id}/decision`, "POST", {action, note: note.trim(), gst_confirmed: gst, police_confirmed: police, version: d.version}),
      r => { setD(r); setNotice("Decision saved."); setAction(""); setNote(""); setGst(false); setPolice(false); }); };
  const back = <Link href="/reclaim/accounts" className="button-text rcl-back"><ArrowLeft aria-hidden="true"/>All accounts</Link>;
  if (!d) return <div className="rcl">{back}<ErrorMessage error={error}/>{!error && <p className="muted">Loading…</p>}</div>;
  const choices = ACTIONS.filter(([a]) => allowed(d, a)); const needsTick = action === "approve" && !!d.gstin && d.gst_outcome !== "verified"; const needsPolice = action === "approve" && d.needs_police;
  const hasPolice = d.documents.some(x => x.kind === "police");
  return <div className="rcl">{back}
    <div className="page-heading"><div><p className="eyebrow">SevaSutra · {HOLDER[d.holder]} · {d.code}</p><h1>{d.trade_name || d.legal_name}</h1>{d.trade_name && <p className="muted">{d.legal_name}</p>}</div><Pill r={d}/></div>
    {notice && <p role="status" className="success-notice">{notice}</p>}<ErrorMessage error={error}/>
    {d.review_note && <p className="rcl-note">Last decision note: “{d.review_note}”</p>}
    {d.documents_missing && <p className="rcl-warn"><TriangleAlert aria-hidden="true"/>{d.documents_missing}</p>}
    <div className="rcl-columns"><div className="rcl-stack">
      {d.provider_status !== "none" && <section className="rcl-card"><h2>Application to offer services</h2><dl className="rcl-facts">
        {([["Services", d.services.join(", ") || "—"], ["Works in", d.work_cities.join(", ") || "—"], ["Experience", d.experience || "—"], ...(d.qualification ? [["Training", d.qualification]] : []),
          ["Sent", date(d.submitted_at)]] as [string, string][]).map(([k, x]) => <div key={k}><dt>{k}</dt><dd>{x}</dd></div>)}
        <div><dt>PAN</dt><dd>{pan ? <span className="rcl-mono">{pan}</span> : d.pan_last4 ? <>ending {d.pan_last4} {d.can_review && <button type="button" className="button-text" disabled={busy}
          onClick={() => void run(() => api.request<{pan: string}>(`/reclaim/admin/accounts/${id}/pan`), r => setPan(r.pan))}><Eye aria-hidden="true"/>Show full PAN</button>}</> : "—"}</dd></div></dl>
        <h3>Documents</h3>{d.documents.length ? <ul className="rcl-docs">{d.documents.map(x => <li key={x.id}><span className="rcl-doc"><FileText aria-hidden="true"/>
          <button type="button" className="button-text" onClick={() => setViewing({url: `/api/reclaim/admin/accounts/${id}/documents/${x.id}`, title: `${DOC_LABEL[x.kind] || x.kind}: ${d.trade_name || d.legal_name}`, filename: x.filename})}>{DOC_LABEL[x.kind] || x.kind}</button><small>{Math.ceil(x.size / 1024)} KB · {date(x.created_at)}</small></span></li>)}</ul> : <p className="muted">No documents.</p>}
        {(d.needs_police || d.requested_needs_police || d.police_checked_at) && <p>Police verification (family care): {d.police_checked_at ? <span className="rcl-badge-ok">Checked {date(d.police_checked_at)}</span>
          : <span className="rcl-badge-wait">{hasPolice ? "Uploaded, not checked yet: family care requests are hidden from them" : "Not uploaded"}</span>}</p>}
        {d.can_review && d.provider_status === "approved" && d.needs_police && !d.police_checked_at && hasPolice && <button type="button" className="button-secondary" disabled={busy}
          onClick={() => void run(() => api.request<Detail>(`/reclaim/admin/accounts/${id}/police-checked`, "POST", {}), r => { setD(r); setNotice("Police verification marked as checked. Family care requests are now shown to them."); })}>
          Mark police verification checked</button>}
        <p className="muted">Opening the PAN or a document is recorded in the history.</p>{viewing && <DocumentViewer doc={viewing} onClose={() => { setViewing(null); void load(); }}/>}</section>}
      {d.provider_status !== "none" && <StaffProfile d={d} busy={busy} run={run} reload={load} setNotice={setNotice}/>}
      {d.gstin && <section className="rcl-card"><h2>GST check</h2>
        {d.gst_outcome && <div className={`rcl-gst ${GST_OUTCOME[d.gst_outcome][1]}`}><strong>{GST_OUTCOME[d.gst_outcome][0]}</strong>{d.gst_check.problem && <span>{d.gst_check.problem}</span>}</div>}
        <dl className="rcl-facts"><div><dt>GSTIN</dt><dd className="rcl-mono">{d.gstin}</dd></div>
          {d.gst_check.legal_name && <><div><dt>Legal name on the register</dt><dd>{d.gst_check.legal_name}</dd></div><div><dt>Status on the register</dt><dd>{d.gst_check.gst_status || "—"}</dd></div></>}
          <div><dt>GST state</dt><dd>{d.gst_check.state || d.gst_state}</dd></div><div><dt>Confirmed</dt><dd>{d.gst_confirmed_at ? date(d.gst_confirmed_at) : "Not yet"}</dd></div></dl>
        {!d.gst_state_matches && <p className="rcl-warn"><TriangleAlert aria-hidden="true"/>The GST state is not the state of the city given. This can be a branch; ask if unsure.</p>}
        {d.can_review && d.gst_auto_ready && <div><button type="button" className="button-secondary" disabled={busy} onClick={() => void run(() => api.request<Detail>(`/reclaim/admin/accounts/${id}/gst-check`, "POST", {}), r => { setD(r); setNotice("GST checked."); })}>Check GST again</button></div>}
        {d.gst_outcome !== "verified" && <p><a href="https://services.gst.gov.in/services/searchtp" target="_blank" rel="noopener noreferrer">Search this GSTIN on the GST portal<ExternalLink aria-hidden="true"/></a>.</p>}</section>}
      {d.has_selfie && <FacePair id={id} docs={d.documents}/>}
      <section className="rcl-card"><h2>Contact</h2><dl className="rcl-facts">
        {([[d.holder === "business" ? "Contact person" : "Name", d.contact_name], ["Mobile", d.phone], ["Email", d.email || "None (signs in by mobile)"], ["Address", [d.address, d.pincode].filter(Boolean).join(", ")],
          ["City", d.city.replace(/, ([A-Z]{2})$/, (_, code) => `, ${countryName(code)}`)],
          ["Accepted terms", `${d.terms_version}, ${date(d.terms_accepted_at)}`]] as [string, string][]).map(([k, x]) => <div key={k}><dt>{k}</dt><dd>{x}</dd></div>)}
        <div><dt>Registered from</dt><dd>{d.registered_from ? <a href={d.registered_from.map} target="_blank" rel="noopener noreferrer">Open map{d.registered_from.accuracy ? ` (±${d.registered_from.accuracy} m)` : ""}</a> : "Not recorded (registered before locations were kept)"}</dd></div></dl></section>
      {d.members.length > 0 && <section className="rcl-card"><h2>People</h2><ul className="rcl-people">{d.members.map(x => <li key={x.id}><strong>{x.full_name}</strong> {x.email}<small>{x.role === "owner" ? "Owner" : "Team member"} · {x.status}</small>
        {d.can_review && x.status === "active" && <button type="button" className="button-text" disabled={busy} onClick={() => void run(() => api.request<{url: string; email: string; expires_minutes: number}>(`/reclaim/admin/accounts/${id}/members/${x.id}/reset-link`, "POST", {}), setReset)}>Create password reset link for {x.full_name}</button>}</li>)}</ul>
        {reset && <div className="rcl-invite rcl-reset-link" role="status"><strong>Reset link for {reset.email}</strong><p>Send it to them yourself. It works once and expires in {reset.expires_minutes} minutes.</p>
          <div className="rcl-copy"><input readOnly value={reset.url} aria-label="Password reset link" onFocus={e => e.target.select()}/><button type="button" className="button-secondary" onClick={() => void navigator.clipboard.writeText(reset.url)}><Copy aria-hidden="true"/>Copy link</button></div></div>}</section>}
    </div><div className="rcl-stack">
      {d.requested_services.length > 0 && <AddedServices d={d} busy={busy} onDecide={(action, why, policeOk) => void run(() => api.request<Detail>(`/reclaim/admin/accounts/${id}/requested-services`, "POST", {action, note: why, police_confirmed: policeOk, version: d.version}),
        r => { setD(r); setNotice(action === "approve" ? "Services added." : "Request declined."); })}/>}
      {d.can_review && choices.length > 0 && <form className="rcl-card" onSubmit={decide}><h2>Decision</h2><fieldset disabled={busy} className="rcl-plain">
        <div className="rcl-choices" role="radiogroup" aria-label="Decision">{choices.map(([key, label, help]) => <label key={key} className="rcl-choice"><input type="radio" name="action" checked={action === key} onChange={() => setAction(key)}/><span><strong>{label}</strong><small>{help}</small></span></label>)}</div>
        {needsTick && <label className="rcl-check"><input type="checkbox" checked={gst} onChange={e => setGst(e.target.checked)}/><span>I checked this GSTIN on the GST portal: it is active and the legal name matches.</span></label>}
        {needsPolice && <label className="rcl-check"><input type="checkbox" checked={police} onChange={e => setPolice(e.target.checked)}/><span>{POLICE_TICK}</span></label>}
        {action && <label>{action === "approve" ? "Note (optional)" : "Reason (they see this)"}<textarea rows={3} maxLength={1000} minLength={action === "approve" ? 0 : 10} required={action !== "approve"} value={note} onChange={e => setNote(e.target.value)}/></label>}
        <div className="form-actions"><button className="button-primary" disabled={!action || (needsTick && !gst) || (needsPolice && !police)}>{busy ? "Saving…" : "Save decision"}</button></div></fieldset></form>}
      {!d.can_review && <p className="rcl-note">A RECLAIM Reviewer or Manager decides applications.</p>}
      {d.provider_status === "approved" && <section className="rcl-card"><h2>Subscription</h2>
        <p>{d.subscribed_until ? `Paid until ${shortDate(d.subscribed_until)}.` : "No active subscription: requests for subscription services are hidden from this provider."}</p>
        {d.can_record_payment && <form className="rcl-plain" onSubmit={e => { e.preventDefault(); void run(() => api.request<Detail>(`/reclaim/admin/accounts/${id}/subscriptions`, "POST", {months, reference: reference.trim()}), r => { setD(r); setReference(""); setNotice("Payment recorded."); }); }}>
          <div className="rcl-fields"><div className="rcl-field"><ChoicePicker label="Months" value={String(months)} onChange={x => setMonths(Number(x))}
            choices={[1, 3, 6, 12].map(n => ({value: String(n), label: `${n} month${n > 1 ? "s" : ""}`, text: `${n} × ₹${Number(d.subscription_fee).toLocaleString("en-IN")}`}))}/></div>
            <label>Payment reference<input required minLength={3} maxLength={120} placeholder="UPI or bank reference" value={reference} onChange={e => setReference(e.target.value)}/></label></div>
          <div className="form-actions"><button className="button-secondary" disabled={busy}>Record payment</button></div></form>}
        {d.subscriptions.length > 0 && <ul className="rcl-people">{d.subscriptions.map(s => <li key={s.id}><strong>{shortDate(s.starts_on)} – {shortDate(s.ends_on)}</strong><small>₹{Number(s.amount).toLocaleString("en-IN")} · {s.reference}</small></li>)}</ul>}</section>}
      <section className="rcl-card"><h2>History</h2><ol className="rcl-history">{d.history.map((h, i) => <li key={i}><strong>{HISTORY[h.action] || h.action}</strong><small>{date(h.at)} · {h.by || "SevaSutra (automatic)"}</small>{h.note && <p>“{h.note}”</p>}</li>)}</ol></section>
    </div></div>
  </div>;
}

/** An approved provider asked to offer services in a new group. */
function AddedServices({d, busy, onDecide}: {d: Detail; busy: boolean; onDecide: (action: "approve" | "decline", note: string, police: boolean) => void}) {
  const [declining, setDeclining] = useState(false); const [note, setNote] = useState(""); const [police, setPolice] = useState(false);
  const needsPolice = d.requested_needs_police && !d.police_checked_at;
  return <section className="rcl-card rcl-invite"><h2>Wants to add services</h2><p><strong>{d.requested_services.join(", ")}</strong></p>
    <p className="muted">Already approved for: {d.services.join(", ")}. Check the training and documents above before approving.</p>
    {d.can_review && (declining
      ? <form className="rcl-plain" onSubmit={e => { e.preventDefault(); onDecide("decline", note.trim(), false); }}><label>Reason (they see this)<textarea required minLength={10} maxLength={1000} rows={3} value={note} onChange={e => setNote(e.target.value)}/></label>
          <div className="rcl-row"><button className="button-primary" disabled={busy}>Decline</button><button type="button" className="button-secondary" onClick={() => setDeclining(false)}>Cancel</button></div></form>
      : <>{needsPolice && <label className="rcl-check"><input type="checkbox" checked={police} onChange={e => setPolice(e.target.checked)}/><span>{POLICE_TICK}</span></label>}
        <div className="rcl-row"><button type="button" className="button-primary" disabled={busy || (needsPolice && !police)} onClick={() => onDecide("approve", "", police)}>Approve {d.requested_services.length > 1 ? "these services" : d.requested_services[0]}</button>
          <button type="button" className="button-secondary" onClick={() => setDeclining(true)}>Decline</button></div></>)}</section>;
}

/** The live photo beside the photo ID, for a reviewer to compare. Loaded only on request; each look is recorded. */
function FacePair({id, docs}: {id: string; docs: Doc[]}) {
  const [shown, setShown] = useState<{label: string; src: string | null}[] | null>(null);
  const pick = (kind: string) => docs.find(x => x.kind === kind);
  useEffect(() => () => { shown?.forEach(x => x.src && URL.revokeObjectURL(x.src)); }, [shown]);
  async function show() {
    const pairs: [string, Doc | undefined][] = [["Live photo", pick("selfie")], ["Photo ID", pick("id_proof") || pick("pan")]];
    setShown(await Promise.all(pairs.map(async ([label, doc]) => {
      if (!doc || !doc.content_type.startsWith("image/")) return {label, src: null};
      const r = await fetch(`/api/reclaim/admin/accounts/${id}/documents/${doc.id}`, {cache: "no-store"});
      return {label, src: r.ok ? URL.createObjectURL(await r.blob()) : null};
    })));
  }
  return <section className="rcl-card"><h2>Is it the same person?</h2>
    {!shown ? <><p className="muted">Compare the live photo with the photo ID. Automatic face matching can be added once Cashfree Secure ID is active.</p>
        <div><button type="button" className="button-secondary" onClick={() => void show()}>Show photos</button></div></>
      : <div className="rcl-faces">{shown.map(x => <figure key={x.label}>{x.src
          // eslint-disable-next-line @next/next/no-img-element -- an in-memory private photo
          ? <img src={x.src} alt={x.label}/> : <div className="rcl-live-empty"><span>{x.label === "Photo ID" ? "The photo ID is a PDF or missing; open it from Documents." : "Not available."}</span></div>}<figcaption>{x.label}</figcaption></figure>)}</div>}</section>;
}

/** Staff view of the public profile: qualification check, ratings (hide unfair reviews with a reason) and the provider's suggestions. */
function StaffProfile({d, busy, run, reload, setNotice}: {d: Detail; busy: boolean; run: <T>(fn: () => Promise<T>, done?: (r: T) => void) => Promise<void>;
  reload: () => Promise<void>; setNotice: (x: string) => void}) {
  const [hiding, setHiding] = useState(""); const [why, setWhy] = useState("");
  const setHidden = (id: string, hidden: boolean, note = "") => void run(() => api.request(`/reclaim/admin/reviews/${id}`, "POST", {hidden, note}),
    () => { setHiding(""); setWhy(""); setNotice(hidden ? "Review hidden." : "Review shown again."); void reload(); });
  const checked = d.provider_status === "approved" && !!d.qualification_checked_at;
  return <section className="rcl-card"><h2>Profile and ratings</h2>
    <p className="muted">Requesters see this profile once the provider responds to their request. Phone, address, PAN and documents are never shown.</p>
    <dl className="rcl-facts">
      <div><dt>About</dt><dd>{d.about || "—"}</dd></div>
      <div><dt>Languages</dt><dd>{d.languages.join(", ") || "—"}</dd></div>
      <div><dt>Training</dt><dd>{d.qualification || "—"} {d.qualification && (checked ? <span className="rcl-badge-ok">Checked {date(d.qualification_checked_at)}</span>
        : <span className="rcl-badge-wait">Not checked</span>)}</dd></div>
      <div><dt>Rating</dt><dd><RatingLine rating={d.rating}/></dd></div></dl>
    {d.qualification && !checked && d.provider_status === "approved" && <button type="button" className="button-secondary" disabled={busy}
      onClick={() => void run(() => api.request(`/reclaim/admin/accounts/${d.id}/qualification-checked`, "POST", {}), () => { setNotice("Training marked as checked."); void reload(); })}>
      Mark training checked</button>}
    <h3>Reviews</h3>{d.reviews.length ? <ul className="rcl-reviews">{d.reviews.map(r => <ReviewItem key={r.id} r={r} by={d.trade_name || d.legal_name}><div className="rcl-review-staff"><small className="muted">Request <Link href={`/reclaim/cases/${r.case_id}`}>{r.case_code}</Link></small>{" "}
      {r.hidden ? <button type="button" className="button-text" disabled={busy} onClick={() => setHidden(r.id, false)}>Show again</button>
        : hiding === r.id ? <form className="rcl-inline-form" onSubmit={e => { e.preventDefault(); setHidden(r.id, true, why.trim()); }}>
          <label>Why hide it?<input value={why} onChange={e => setWhy(e.target.value)} minLength={10} maxLength={300} required/></label>
          <button className="button-secondary" disabled={busy || why.trim().length < 10}>Hide review</button>
          <button type="button" className="button-text" onClick={() => setHiding("")}>Cancel</button></form>
        : <button type="button" className="button-text" disabled={busy} onClick={() => { setHiding(r.id); setWhy(""); }}>Hide…</button>}</div></ReviewItem>)}</ul>
      : <p className="muted">No reviews yet.</p>}
    {!!d.suggestions.length && <><h3>Suggested by this provider</h3><ul className="rcl-list">{d.suggestions.map(x => <li key={x.id}>
      {x.kind === "service" ? "Service" : "Place"}: <strong>{x.name}</strong> — {x.status === "pending" ? "waiting" : x.status}{x.note && x.status === "declined" ? ` (${x.note})` : ""}</li>)}</ul>
      <p className="muted">Approve or decline suggestions in <Link href="/reclaim">Setup</Link>.</p></>}
  </section>;
}
