"use client";
/* RECLAIM disputes. Staff assign each dispute to an arbitrator (a user with the RECLAIM Arbitrator role); the arbitrator sees only
   the disputes assigned to them, reads both sides and the files, and decides how the held payment is divided. */
import {useCallback, useEffect, useState, type FormEvent} from "react";
import Link from "next/link";
import {useParams} from "next/navigation";
import {ArrowLeft, Scale} from "lucide-react";
import {api} from "@/lib/api";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {FileList, PaymentFacts, type Job} from "./job";
import {History, type Event} from "./history";
import {rupees} from "./portal";
import "./reclaim.css";

type Status = "waiting" | "assigned" | "decided";
type Row = {id: string; code: string; raised_by: "requester" | "provider"; reason: string; reply: string; status: Status; status_text: string; provider_amount: string | null; decision: string;
  decided_at: string | null; created_at: string; version: number; case_id: string; case_code: string; title: string; service: string; requester: string; provider: string;
  amount: string | null; arbitrator: {id: string; name: string} | null; assigned_at: string | null};
type Arbitrator = {id: string; name: string; email: string; open: number};
const date = (x?: string | null) => x ? new Date(x).toLocaleString("en-IN", {day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit"}) : "—";
const Pill = ({r}: {r: {status: Status; status_text: string}}) => <span className={`rcl-pill ${r.status === "waiting" ? "is-wait" : r.status === "assigned" ? "is-on" : "is-good"}`}>{r.status_text}</span>;
const who = (r: Row) => r.raised_by === "requester" ? `${r.requester} (requester)` : `${r.provider} (provider)`;

export function ReclaimDisputesAdmin() {
  const [tab, setTab] = useState<Status | "all">("waiting"); const [data, setData] = useState<{items: Row[]; counts: Partial<Record<Status, number>>; arbitrators: Arbitrator[]} | null>(null);
  const [error, setError] = useState<unknown>(null); const [pick, setPick] = useState<Record<string, string>>({}); const [busy, setBusy] = useState(""); const [notice, setNotice] = useState("");
  const load = useCallback(() => api.request<NonNullable<typeof data>>(`/reclaim/admin/disputes?status=${tab}`).then(x => { setData(x); setError(null); }).catch(setError), [tab]);
  useEffect(() => { void load(); }, [load]);
  async function assign(r: Row) {
    setBusy(r.id); setError(null); setNotice("");
    try { const x = await api.request<Row>(`/reclaim/admin/disputes/${r.id}/assign`, "POST", {arbitrator_id: pick[r.id], version: r.version}); setNotice(`${x.code} assigned to ${x.arbitrator?.name}.`); await load(); }
    catch (x) { setError(x); } finally { setBusy(""); }
  }
  return <div className="rcl">
    <div className="page-heading"><div><p className="eyebrow">RECLAIM</p><h1>Disputes</h1><p className="muted">A requester or provider raised a problem; the payment stays held. Assign each dispute to an arbitrator, who decides how it is divided.</p></div></div>
    <div className="rcl-tabs" role="tablist" aria-label="Disputes">{([["waiting", "To assign"], ["assigned", "With an arbitrator"], ["decided", "Decided"], ["all", "All"]] as const).map(([key, label]) =>
      <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setTab(key)}>{label}{key !== "all" && <span className="rcl-count">{data?.counts[key] || 0}</span>}</button>)}</div>
    {notice && <p role="status" className="success-notice">{notice}</p>}<ErrorMessage error={error}/>
    {data && !data.arbitrators.length && <p className="rcl-note">Nobody has the RECLAIM Arbitrator role yet. Give it to a user under Users, then assign disputes here.</p>}
    <section className="rcl-card"><div className="table-scroll"><table className="rcl-table"><thead><tr><th>Dispute</th><th>Raised by</th><th>Amount held</th><th>Raised</th><th>Status</th><th>Arbitrator</th></tr></thead>
      <tbody>{data?.items.map(r => <tr key={r.id}><td><Link href={`/reclaim/cases/${r.case_id}`}><strong>{r.title}</strong></Link><small>{r.code} · {r.case_code} · {r.service}</small><small>“{r.reason.slice(0, 140)}{r.reason.length > 140 ? "…" : ""}”</small></td>
        <td>{who(r)}</td><td>{rupees(r.amount)}</td><td>{date(r.created_at)}</td><td><Pill r={r}/></td>
        <td>{r.status === "decided" ? <>{r.arbitrator?.name}<small>Provider: {rupees(r.provider_amount)}</small></>
          : <div className="rcl-assign"><label className="sr-only" htmlFor={`arb-${r.id}`}>Arbitrator for {r.code}</label>
              <select id={`arb-${r.id}`} value={pick[r.id] ?? r.arbitrator?.id ?? ""} onChange={e => setPick({...pick, [r.id]: e.target.value})}><option value="">Choose…</option>
                {data.arbitrators.map(a => <option key={a.id} value={a.id}>{a.name} ({a.open} open)</option>)}</select>
              <button type="button" className="button-secondary" disabled={!pick[r.id] || pick[r.id] === r.arbitrator?.id || busy === r.id} onClick={() => void assign(r)}>{r.arbitrator ? "Reassign" : "Assign"}</button></div>}</td></tr>)}
        {data && !data.items.length && <tr><td colSpan={6} className="muted">{tab === "waiting" ? "No dispute is waiting for an arbitrator." : "No disputes here."}</td></tr>}
        {!data && !error && <tr><td colSpan={6} className="muted">Loading…</td></tr>}</tbody></table></div></section></div>;
}

export function ReclaimArbitrationList() {
  const [items, setItems] = useState<Row[] | null>(null); const [error, setError] = useState<unknown>(null);
  useEffect(() => { void api.request<{items: Row[]}>("/reclaim/arbitration/disputes").then(x => setItems(x.items)).catch(setError); }, []);
  return <div className="rcl">
    <div className="page-heading"><div><p className="eyebrow">RECLAIM</p><h1>My disputes to decide</h1><p className="muted">Disputes RECLAIM assigned to you. Read both sides and the files, then decide how much of the payment the provider receives.</p></div></div>
    <ErrorMessage error={error}/>
    <section className="rcl-card"><div className="table-scroll"><table className="rcl-table"><thead><tr><th>Dispute</th><th>Raised by</th><th>Amount held</th><th>Assigned</th><th>Status</th></tr></thead>
      <tbody>{items?.map(r => <tr key={r.id}><td><Link href={`/reclaim/arbitration/${r.id}`}><strong>{r.title}</strong></Link><small>{r.code} · {r.case_code} · {r.service}</small></td>
        <td>{who(r)}</td><td>{rupees(r.amount)}</td><td>{date(r.assigned_at)}</td><td><Pill r={r}/></td></tr>)}
        {items && !items.length && <tr><td colSpan={5} className="muted">No disputes are assigned to you.</td></tr>}
        {!items && !error && <tr><td colSpan={5} className="muted">Loading…</td></tr>}</tbody></table></div></section></div>;
}

type Party = {name: string; code: string; city: string; since: string};
type Detail = Row & {case: {code: string; title: string; service: string; city: string; locality: string; address: string; details: string; preferred_date: string | null; budget: string | null; model: string};
  agreed: {provider: string; price: string; kind: string; included: string[]; note: string; available_on: string | null}; requester_account: Party; provider_account: Party; job: Job; history: Event[]};

export function ReclaimArbitrationCase() {
  const {id} = useParams<{id: string}>(); const [d, setD] = useState<Detail | null>(null); const [error, setError] = useState<unknown>(null);
  const [amount, setAmount] = useState(""); const [text, setText] = useState(""); const [confirm, setConfirm] = useState(false); const [busy, setBusy] = useState(false);
  const load = useCallback(() => api.request<Detail>(`/reclaim/arbitration/disputes/${id}`).then(setD).catch(setError), [id]);
  useEffect(() => { void load(); }, [load]);
  async function decide(e: FormEvent) {
    e.preventDefault(); if (!d) return;
    if (!confirm) { setConfirm(true); return; }
    setBusy(true); setError(null);
    try { setD(await api.request<Detail>(`/reclaim/arbitration/disputes/${id}/decision`, "POST", {provider_amount: amount, decision: text.trim(), version: d.version})); setConfirm(false); }
    catch (x) { setError(x); setConfirm(false); } finally { setBusy(false); }
  }
  const back = <Link href="/reclaim/arbitration" className="button-text rcl-back"><ArrowLeft aria-hidden="true"/>My disputes</Link>;
  if (!d) return <div className="rcl">{back}<ErrorMessage error={error}/>{!error && <p className="muted">Loading…</p>}</div>;
  const p = d.job.payment; const held = Number(p?.amount || d.agreed.price); const gross = Math.min(Math.max(Number(amount) || 0, 0), held);
  const commission = Math.round(gross * Number(p?.commission_percent || 0)) / 100;
  const files = `/api/reclaim/arbitration/disputes/${d.id}/files`;
  const raised = d.raised_by === "requester" ? d.requester_account.name : d.provider_account.name; const other = d.raised_by === "requester" ? d.provider_account.name : d.requester_account.name;
  return <div className="rcl">{back}
    <div className="page-heading"><div><p className="eyebrow">RECLAIM · {d.code} · {d.case.code} · {d.case.service}</p><h1>{d.case.title}</h1></div><Pill r={d}/></div>
    <ErrorMessage error={error}/>
    <div className="rcl-columns"><div className="rcl-stack">
      <section className="rcl-card"><h2><Scale aria-hidden="true"/>The two sides</h2><dl className="rcl-facts">
        <div><dt>{raised} ({d.raised_by}) raised it on {date(d.created_at)}</dt><dd>{d.reason}</dd></div>
        <div><dt>{other}&apos;s reply</dt><dd>{d.reply || "No reply yet."}</dd></div></dl></section>
      <section className="rcl-card"><h2>What was agreed</h2><dl className="rcl-facts">
        {([["Requester", `${d.requester_account.name} (${d.requester_account.code})`], ["Provider", `${d.provider_account.name} (${d.provider_account.code})`],
          ["Agreed price", rupees(d.agreed.price)], ["Terms", d.agreed.kind === "accept" ? "Accepted the request as posted" : `Different terms${d.agreed.available_on ? `, on ${d.agreed.available_on}` : ""}`],
          ["Included", d.agreed.included.join(", ") || "—"], ["Provider's note", d.agreed.note || "—"], ["Where", `${d.case.locality}, ${d.case.city}`], ["Preferred date", d.case.preferred_date || "Flexible"],
          ["Request", d.case.details], ["Proof sent", d.job.delivered_at ? date(d.job.delivered_at) : "No: the job was never marked complete"]] as [string, string][]).map(([k, x]) => <div key={k}><dt>{k}</dt><dd>{x}</dd></div>)}</dl></section>
      <section className="rcl-card"><h2>Files</h2>{d.job.files.length ? <FileList files={d.job.files} base={files}/> : <p className="muted">No files.</p>}
        <p className="muted">Proof comes from the provider; evidence from either side, marked in each file name.</p></section>
      <History events={d.history}/>
    </div><div className="rcl-stack">
      {p && <section className="rcl-card"><h2>Payment</h2><PaymentFacts p={p} side="staff"/></section>}
      {d.status === "assigned" ? <form className="rcl-card" onSubmit={e => void decide(e)}><h2>Your decision</h2><fieldset disabled={busy} className="rcl-plain">
          <label>The provider receives (₹, before commission)<input type="number" inputMode="decimal" required min={0} max={held} step="0.01" value={amount} onChange={e => { setAmount(e.target.value); setConfirm(false); }}/>
            <small>Between ₹0 (a full refund) and {rupees(held)} (all of it to the provider).</small></label>
          <div className="rcl-row"><button type="button" className="button-text" onClick={() => setAmount(String(held))}>All to the provider</button><button type="button" className="button-text" onClick={() => setAmount(String(Math.round(held * 50) / 100))}>Half each</button><button type="button" className="button-text" onClick={() => setAmount("0")}>Full refund</button></div>
          {amount !== "" && <div className="rcl-split"><p><span>Provider receives</span><strong>{rupees(gross - commission)}</strong></p>{commission > 0 && <p><span>RECLAIM commission</span><span>{rupees(commission)}</span></p>}
            <p><span>Refunded to the requester</span><strong>{rupees(held - gross)}</strong></p></div>}
          <label>Reasons (both sides see this)<textarea required rows={5} minLength={20} maxLength={3000} value={text} onChange={e => { setText(e.target.value); setConfirm(false); }}/></label>
          <div className="form-actions"><button className="button-primary">{busy ? "Saving…" : confirm ? "Confirm: this is final" : "Record decision"}</button>{confirm && <button type="button" className="button-secondary" onClick={() => setConfirm(false)}>Back</button>}</div>
          {confirm && <p className="rcl-note">The case closes and the payment is divided as shown. This cannot be changed.</p>}</fieldset></form>
        : <section className="rcl-card"><h2>Decision</h2><p>{d.decision}</p><p className="muted">Decided {date(d.decided_at)}.</p></section>}
    </div></div></div>;
}
