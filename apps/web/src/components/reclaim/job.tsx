"use client";
/* After a provider is chosen: the payment RECLAIM holds, proof of completion, accepting the work, and disputes.
   One panel for both sides; the requester's and the provider's pages pass their side. */
import {useCallback, useRef, useState, type FormEvent} from "react";
import {CheckCircle2, Download, FileText, Paperclip, Scale, ShieldCheck, Trash2, TriangleAlert, Upload} from "lucide-react";
import {api} from "@/lib/api";
import {Problem, day, rupees} from "./portal";
import {saveInApp} from "./android";
import {MeetingCard, ProviderLocation, ServiceCard, type Meeting, type Spot} from "./during";

export type Payment = {amount: string; status: "held" | "released" | "refunded" | "split"; method: string; reference: string; paid_at: string; commission_percent: string;
  provider_expected: string; provider_amount: string | null; commission: string | null; refund_amount: string | null; settled_at: string | null; settled_how: string};
export type CaseFile = {id: string; kind: "proof" | "evidence"; filename: string; content_type: string; size: number; created_at: string; expires_at: string; available: boolean;
  downloaded_at: string | null; by: "requester" | "provider"};
export type Dispute = {id: string; code: string; raised_by: "requester" | "provider"; mine: boolean; reason: string; reply: string; status: "waiting" | "assigned" | "decided";
  status_text: string; provider_amount: string | null; decision: string; decided_at: string | null; created_at: string; version: number};
export type Job = {payment: Payment | null; files: CaseFile[]; dispute: Dispute | null; delivered_at: string | null; review_until: string | null; completed_how: string;
  can?: {upload_proof?: boolean; deliver?: boolean; complete?: boolean; dispute: boolean; reply: boolean; evidence: boolean; start?: boolean; meeting?: boolean}; not_downloaded?: string[];
  meeting: Meeting | null; service_started_at: string | null; sharing_location: boolean; provider_location?: Spot | null};

const when = (x?: string | null) => x ? new Date(x).toLocaleString("en-IN", {day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit"}) : "";
const size = (n: number) => n > 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`;

/** Saves a private file through the signed-in session. */
export async function saveFile(url: string, filename: string) {
  const r = await fetch(url, {cache: "no-store"});
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error?.message || "The file could not be downloaded.");
  const blob = await r.blob(); if (await saveInApp(blob, filename)) return;
  const href = URL.createObjectURL(blob); const a = document.createElement("a");
  a.href = href; a.download = filename; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(href), 10_000);
}

export function FileList({files, base, onSaved, onRemove}: {files: CaseFile[]; base: string; onSaved?: () => void; onRemove?: (f: CaseFile) => void}) {
  const [error, setError] = useState<unknown>(null);
  if (!files.length) return null;
  return <><ul className="rcl-files">{files.map(f => <li key={f.id}><FileText aria-hidden="true"/><div><strong>{f.filename}</strong>
      <small>{size(f.size)} · added {when(f.created_at)}{f.available ? ` · kept until ${when(f.expires_at)}` : " · removed"}{f.downloaded_at && " · downloaded"}</small></div>
    {f.available && <button type="button" className="button-secondary" onClick={() => void saveFile(`${base}/${f.id}`, f.filename).then(() => { setError(null); onSaved?.(); }).catch(setError)}>
      <Download aria-hidden="true"/>Download</button>}
    {onRemove && <button type="button" className="button-text danger" aria-label={`Remove ${f.filename}`} onClick={() => onRemove(f)}><Trash2 aria-hidden="true"/></button>}</li>)}</ul>
    <Problem error={error}/></>;
}

export function PaymentFacts({p, side}: {p: Payment; side: "requester" | "provider" | "staff"}) {
  const settled = p.status !== "held";
  const rows: [string, string][] = [["Paid", `${rupees(p.amount)} on ${day(p.paid_at)}`], ["Reference", p.reference]];
  if (!settled) rows.push([side === "provider" ? "You receive" : "Provider receives", `${rupees(p.provider_expected)} when the work is accepted${Number(p.commission_percent) ? ` (after ${Number(p.commission_percent)}% SevaSutra commission)` : ""}`]);
  else rows.push([side === "provider" ? "Released to you" : "Released to the provider", `${rupees(p.provider_amount)}${Number(p.commission) ? ` (after ${rupees(p.commission)} commission)` : ""}`],
                 ["Refunded to the requester", rupees(p.refund_amount)]);
  return <dl className="rcl-facts">{rows.map(([k, x]) => <div key={k}><dt>{k}</dt><dd>{x}</dd></div>)}</dl>;
}

const STATE = {held: "Held by SevaSutra", released: "Released to the provider", refunded: "Refunded", split: "Divided by the arbitrator"};

export function JobPanel({job, side, caseId, status, other, onChange}: {job: Job; side: "requester" | "provider"; caseId: string; status: string; other: string; onChange: (next: unknown) => void}) {
  const [busy, setBusy] = useState(false); const [error, setError] = useState<unknown>(null); const [mode, setMode] = useState<"" | "dispute" | "deliver" | "complete">("");
  const [text, setText] = useState(""); const [reply, setReply] = useState(job.dispute?.reply || ""); const input = useRef<HTMLInputElement>(null);
  const base = `/api/reclaim/portal/jobs/${caseId}/files`;
  async function run(path: string, body: unknown = {}, method: "POST" | "DELETE" = "POST") {
    setBusy(true); setError(null);
    try { onChange(await api.request(path, method, method === "POST" ? body : undefined)); setMode(""); setText(""); } catch (x) { setError(x); } finally { setBusy(false); }
  }
  async function upload(kind: "proof" | "evidence", list: FileList | null) {
    if (!list?.length) return; setBusy(true); setError(null);
    try {
      let last: unknown = null;
      for (const file of Array.from(list)) {
        const form = new FormData(); form.append("file", file, file.name);
        const r = await fetch(`${base}?kind=${kind}`, {method: "POST", body: form}); const json = await r.json();
        if (!r.ok) throw new Error(`${file.name}: ${json.error?.message || "could not be added."}`);
        last = json;
      }
      if (last) onChange(last);
    } catch (x) { setError(x); } finally { setBusy(false); if (input.current) input.current.value = ""; }
  }
  const reload = useCallback(() => void api.request(side === "requester" ? `/reclaim/portal/requests/${caseId}` : `/reclaim/portal/work/${caseId}`).then(onChange).catch(setError), [side, caseId, onChange]);
  const proof = job.files.filter(f => f.kind === "proof"); const evidence = job.files.filter(f => f.kind === "evidence");
  const can = job.can || {dispute: false, reply: false, evidence: false}; const d = job.dispute; const p = job.payment;
  const picker = (kind: "proof" | "evidence", label: string) => <label className="button-secondary rcl-upload"><Upload aria-hidden="true"/>{busy ? "Adding…" : label}
    <input ref={input} type="file" multiple accept="image/*,.heic,.heif,application/pdf" disabled={busy} onChange={e => void upload(kind, e.target.files)}/></label>;

  return <>
    {p && <section className="rcl-card"><h2><ShieldCheck aria-hidden="true"/>Payment · {STATE[p.status]}</h2>
      {p.status === "held" && <p className="muted">{side === "requester" ? `SevaSutra holds your payment. ${other} is paid only when you accept the work (or an arbitrator decides).` : "The requester has paid. SevaSutra holds it and releases it to you when the work is accepted."}</p>}
      <PaymentFacts p={p} side={side}/>
      {p.method === "simulated" && <p className="rcl-note">SevaSutra pilot: payments are simulated. No money moves yet.</p>}</section>}

    {status === "accepted" && <MeetingCard caseId={caseId} meeting={job.meeting} canSet={!!can.meeting} onChange={onChange}/>}
    {side === "provider" && status === "accepted" && <ServiceCard caseId={caseId} started={job.service_started_at} sharing={job.sharing_location} canStart={!!can.start} onChange={onChange}/>}
    {side === "requester" && <ProviderLocation other={other} started={job.service_started_at} spot={job.provider_location} sharing={job.sharing_location} reload={reload}/>}

    {side === "provider" && status === "accepted" && <section className="rcl-card"><h2><Paperclip aria-hidden="true"/>Proof of completion</h2>
      <p className="muted">When the work is done, add photos of it, a receipt or a short report (PDF or photos, up to 10 MB each), then mark the job complete. The requester has a few days to download them and accept.</p>
      <FileList files={proof} base={base} onRemove={f => void run(`/reclaim/portal/jobs/${caseId}/files/${f.id}`, undefined, "DELETE")}/>
      <div className="rcl-row">{picker("proof", proof.length ? "Add more" : "Add proof")}
        {mode === "deliver" ? <span className="rcl-confirm">Mark the job complete? You cannot change the proof after this.<button type="button" className="button-primary" disabled={busy} onClick={() => void run(`/reclaim/portal/work/${caseId}/delivered`)}>Yes, it is done</button><button type="button" className="button-text" onClick={() => setMode("")}>No</button></span>
          : <button type="button" className="button-primary" disabled={!can.deliver || busy} onClick={() => setMode("deliver")}><CheckCircle2 aria-hidden="true"/>Mark job complete</button>}</div>
      {!job.service_started_at && <small className="muted">Start the service first; then you can mark the job complete.</small>}</section>}

    {side === "requester" && status === "accepted" && <p className="rcl-note">When {other} finishes, they send proof of completion here and you are told by email.</p>}

    {status === "delivered" && <section className="rcl-card" id="proof"><h2><Paperclip aria-hidden="true"/>Proof of completion</h2>
      {side === "requester" ? <div className="rcl-status" role="status"><div><strong>{other} says the work is done. Download the proof and check it by {when(job.review_until)}.</strong>
          <p>After that date the files are removed and the work is accepted automatically, releasing the payment to {other}.</p></div></div>
        : <p className="rcl-note">Sent {when(job.delivered_at)}. The requester has until {when(job.review_until)} to accept or raise a problem; after that it is accepted automatically.</p>}
      <FileList files={proof} base={base} onSaved={side === "requester" ? reload : undefined}/>
      {side === "requester" && <div className="rcl-row">
        {mode === "complete" ? <span className="rcl-confirm">Accept the work? {other} is paid and this cannot be undone.<button type="button" className="button-primary" disabled={busy} onClick={() => void run(`/reclaim/portal/requests/${caseId}/complete`)}>Yes, accept</button><button type="button" className="button-text" onClick={() => setMode("")}>No</button></span>
          : <button type="button" className="button-primary" disabled={!can.complete} onClick={() => setMode("complete")}><CheckCircle2 aria-hidden="true"/>Accept completion</button>}
        {!can.complete && !!job.not_downloaded?.length && <small className="muted">Download every file first ({job.not_downloaded.length} left).</small>}</div>}</section>}

    {can.dispute && mode !== "dispute" && <div><button type="button" className="button-text danger" onClick={() => { setError(null); setMode("dispute"); }}><TriangleAlert aria-hidden="true"/>Raise a problem</button></div>}
    {mode === "dispute" && <form className="rcl-card" onSubmit={(e: FormEvent) => { e.preventDefault(); void run(`/reclaim/portal/jobs/${caseId}/dispute`, {reason: text.trim()}); }}>
      <h2><Scale aria-hidden="true"/>Raise a problem</h2>
      <p className="muted">The payment stays with SevaSutra. An independent arbitrator reads both sides, looks at the files and decides how much {side === "requester" ? `${other} receives and how much is refunded to you` : "you receive"}. Their decision is final.</p>
      <label>What went wrong?<textarea required rows={4} minLength={20} maxLength={2000} value={text} onChange={e => setText(e.target.value)}/><small>At least 20 characters. No phone numbers or emails. You can add photos or documents next.</small></label>
      <Problem error={error}/>
      <div className="form-actions"><button className="button-primary" disabled={busy}>{busy ? "Sending…" : "Send to SevaSutra"}</button><button type="button" className="button-secondary" onClick={() => setMode("")}>Cancel</button></div></form>}

    {d && <section className="rcl-card" id="dispute"><h2><Scale aria-hidden="true"/>Dispute {d.code} · {d.status_text}</h2>
      <dl className="rcl-facts"><div><dt>{d.raised_by === side ? "You said" : `${other} said`}</dt><dd>{d.reason}</dd></div>
        <div><dt>{d.raised_by === side ? `${other}'s reply` : "Your reply"}</dt><dd>{d.reply || "—"}</dd></div>
        {d.status === "decided" && <div><dt>Arbitrator&apos;s decision</dt><dd>{d.decision}</dd></div>}</dl>
      {can.reply && <form className="rcl-plain" onSubmit={(e: FormEvent) => { e.preventDefault(); void run(`/reclaim/portal/jobs/${caseId}/dispute/reply`, {reply: reply.trim()}); }}>
        <label>{d.reply ? "Change your side of the story" : "Your side of the story"}<textarea required rows={3} minLength={10} maxLength={2000} value={reply} onChange={e => setReply(e.target.value)}/></label>
        <div><button className="button-secondary" disabled={busy}>Save my reply</button></div></form>}
      {(evidence.length > 0 || can.evidence) && <><h3>Evidence</h3><FileList files={evidence} base={base}/>{can.evidence && <div>{picker("evidence", "Add photos or documents")}</div>}</>}
      {status === "disputed" && <p className="muted">{d.status === "waiting" ? "SevaSutra will assign an arbitrator shortly." : "The arbitrator is reviewing both sides. You will be told by email when they decide."}</p>}</section>}

    {status === "closed" && !d && proof.length > 0 && <section className="rcl-card"><h2><Paperclip aria-hidden="true"/>Proof of completion</h2><FileList files={proof} base={base}/></section>}
    {status === "closed" && <p className="rcl-note is-good"><CheckCircle2 aria-hidden="true"/>{job.completed_how === "arbitration" ? "Closed by the arbitrator's decision." : job.completed_how === "automatic" ? "The work was accepted automatically when the review period ended." : "The work was accepted."}</p>}
    {mode !== "dispute" && <Problem error={error}/>}
  </>;
}
