"use client";
/* Clarifications and disputes with reply deadlines (SLA), internal notes and change requests. */
import Link from "next/link";
import {useEffect, useState} from "react";
import {FilePlus2, MessageSquarePlus, MessagesSquare, Send, StickyNote, X} from "lucide-react";
import {Button} from "@/components/ui/form";
import {StatusBadge} from "@/components/ui/display";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {api} from "@/lib/api";
import {formatDateTime} from "@/lib/format";
import {BidnetPage} from "./shell";
import {deadline, useLoad, type ContractSummary, type Overview} from "./common";

export type Case = {id: string; code: string; kind: "clarification" | "technical" | "dispute"; subject: string; status: string; waiting_on: "buyer" | "supplier" | "nobody";
  due_at: string | null; auction_code: string | null; contract_code: string | null; contract_id: string | null; converted_to: number | null; version: number; created_at: string;
  supplier?: string; own: boolean; messages: {id: string; side: "buyer" | "supplier" | "internal"; from: string; at: string; body: string}[]};
export const KIND: Record<Case["kind"], string> = {clarification: "Clarification", technical: "Technical question", dispute: "Dispute"};

export function waitingText(c: Case, viewer: "buyer" | "supplier") {
  if (c.status !== "open") return c.status === "converted" ? `Became a change request (version ${c.converted_to})` : "Closed";
  const d = deadline(c.due_at);
  const mine = c.waiting_on === viewer;
  return {text: mine ? `Reply ${d.text.toLowerCase()}` : `Waiting for the ${viewer === "buyer" ? "supplier" : "buyer"} · ${d.text.toLowerCase()}`, tone: mine ? d.tone : "ok" as const};
}

export function Thread({c, viewer}: {c: Case; viewer: "buyer" | "supplier"}) {
  return <div className="bn-msgs">{c.messages.map(m => <article key={m.id} className={`bn-msg is-${m.side}`}><header>{m.from}<small>{m.side === "internal" ? "Internal note · not shown to supplier · " : ""}{formatDateTime(m.at)}</small></header>
    <p style={{margin: 0, whiteSpace: "pre-wrap"}}>{m.body}</p></article>)}
    {viewer === "supplier" && !c.own && <p className="bn-muted">Asked by another supplier; the buyer&apos;s answer is shared with every invited supplier.</p>}</div>;
}

export function BidnetDisputes({caseId}: {caseId?: string}) {
  const [status, setStatus] = useState("open");
  const {data, error, setError, reload} = useLoad<{items: Case[]}>(`/bidnet/cases?status=${status}`);
  const [openId, setOpenId] = useState(caseId);
  const [creating, setCreating] = useState(false);
  const threads = data?.items ?? [];
  const t = threads.find(x => x.id === openId) ?? threads[0];
  return <BidnetPage title="Disputes & clarifications" intro="Questions before and during an auction, and disputes after the PO. Each thread has a reply deadline; a dispute on a contract can become a change request that creates a new contract version.">
    <ErrorMessage error={error}/>
    <div className="bn-actions"><select aria-label="Show" value={status} onChange={e => setStatus(e.target.value)}><option value="open">Open threads</option><option value="closed">Closed</option><option value="converted">Became change requests</option><option value="">All</option></select>
      <Button variant="secondary" icon={MessageSquarePlus} onClick={() => setCreating(!creating)}>New thread</Button></div>
    {creating && <NewThread onDone={(c) => { setCreating(false); setStatus("open"); setOpenId(c.id); reload(); }} onCancel={() => setCreating(false)}/>}
    <div className="bn-thread">
      <section className="bn-card" aria-labelledby="bn-o"><h2 id="bn-o"><MessagesSquare aria-hidden="true"/>Threads</h2>
        {data && !threads.length && <p className="bn-muted">Nothing here.</p>}
        {threads.map(x => { const w = waitingText(x, "buyer"); return <button key={x.id} type="button" className="bn-pick" aria-pressed={x.id === t?.id} onClick={() => setOpenId(x.id)}>
          <strong>#{x.code} · {KIND[x.kind]}</strong><span>{x.subject}</span><small>{x.contract_code ?? x.auction_code} · {x.supplier}</small>
          {typeof w === "string" ? <span className="bn-muted">{w}</span> : <span className={`bn-sla is-${w.tone}`}>{w.text}</span>}</button>; })}
      </section>
      {t ? <Detail key={t.id + t.version} c={t} onChanged={reload} onError={setError}/> : <section className="bn-card"><p className="bn-muted">Choose a thread.</p></section>}
    </div>
  </BidnetPage>;
}

function Detail({c, onChanged, onError}: {c: Case; onChanged: () => void; onError: (e: unknown) => void}) {
  const [text, setText] = useState("");
  const [cr, setCr] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const w = waitingText(c, "buyer");
  async function run(path: string, body: object, done: string) {
    setBusy(true);
    try { await api.request(`/bidnet/cases/${c.id}/${path}`, "POST", {version: c.version, ...body}); setText(""); setNote(done); onChanged(); } catch (e) { onError(e); } finally { setBusy(false); }
  }
  return <section className="bn-card" aria-labelledby="bn-t"><h2 id="bn-t">#{c.code} · {c.subject}</h2>
    <p className="bn-muted">{KIND[c.kind]} · {c.contract_code ? <Link href={`/bidnet/contracts?id=${c.contract_id}`}>{c.contract_code}</Link> : c.auction_code} · {c.supplier} · {typeof w === "string" ? w : <span className={`bn-sla is-${w.tone}`}>{w.text}</span>} · <StatusBadge status={c.status}/></p>
    <Thread c={c} viewer="buyer"/>
    {c.status === "open" && <>
      <textarea aria-label="Reply" value={text} onChange={e => setText(e.target.value)} placeholder={c.kind === "clarification" ? "Reply. Answers to clarifications are shared with every invited supplier." : "Reply to the supplier, or add an internal note"}/>
      <div className="bn-actions"><Button icon={Send} disabled={busy || !text.trim()} onClick={() => run("messages", {body: text}, "Reply sent.")}>Send reply</Button>
        <Button variant="secondary" icon={StickyNote} disabled={busy || !text.trim()} onClick={() => run("messages", {body: text, internal: true}, "Internal note added.")}>Add internal note</Button>
        {c.kind === "dispute" && c.contract_id && <Button variant="secondary" icon={FilePlus2} onClick={() => setCr(cr === null ? "" : null)}>Convert to change request</Button>}
        <Button variant="text" icon={X} disabled={busy} onClick={() => run("close", {}, "Thread closed.")}>Close thread</Button></div>
      {cr !== null && <div className="bn-card"><h3>Change request from #{c.code}</h3>
        <label className="bn-muted">Describe the requested change<textarea value={cr} onChange={e => setCr(e.target.value)} placeholder="e.g. Deliver the balance 20 plates by 30 Dec; contract value unchanged"/></label>
        <div className="bn-actions"><Button disabled={busy || cr.trim().length < 10} onClick={() => run("change-request", {change: cr}, `A new version of ${c.contract_code} was created as a draft. Edit it in POs & contracts and submit it for approval.`)}>Create new contract version</Button></div></div>}</>}
    {note && <p className="bn-note" role="status">{note}</p>}
  </section>;
}

function NewThread({onDone, onCancel}: {onDone: (c: Case) => void; onCancel: () => void}) {
  const overview = useLoad<Overview>("/bidnet/overview");
  const contracts = useLoad<{items: ContractSummary[]}>("/bidnet/contracts");
  const [form, setForm] = useState({kind: "clarification" as Case["kind"], ref: "", supplier_id: "", subject: "", body: ""});
  const [suppliers, setSuppliers] = useState<{supplier_id: string; supplier: string}[]>([]);
  const [error, setError] = useState<unknown>(null);
  const isContract = form.ref.startsWith("c:");
  useEffect(() => {
    if (!form.ref.startsWith("a:")) return;
    let live = true;
    api.request<{items: {supplier_id: string; supplier: string; participation: string}[]}>(`/auctions/${form.ref.slice(2)}/participants`)
      .then(r => { if (live) setSuppliers([...new Map(r.items.filter(p => p.participation !== "revoked").map(p => [p.supplier_id, p])).values()]); }).catch(setError);
    return () => { live = false; };
  }, [form.ref]);
  async function save() {
    try {
      const body = {kind: form.kind, subject: form.subject, body: form.body, ...(isContract ? {contract_id: form.ref.slice(2)} : {auction_id: form.ref.slice(2), supplier_id: form.supplier_id})};
      onDone(await api.request<Case>("/bidnet/cases", "POST", body));
    } catch (e) { setError(e); }
  }
  return <section className="bn-card"><h2><MessageSquarePlus aria-hidden="true"/>New thread</h2>
    <ErrorMessage error={error}/>
    <div className="bn-form">
      <label>Type<select value={form.kind} onChange={e => setForm({...form, kind: e.target.value as Case["kind"], ref: ""})}>{Object.entries(KIND).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
      <label>About<select value={form.ref} onChange={e => setForm({...form, ref: e.target.value, supplier_id: ""})}><option value="">Choose…</option>
        {form.kind !== "dispute" && <optgroup label="Auctions">{overview.data?.auctions.map(a => <option key={a.id} value={`a:${a.id}`}>{a.code} · {a.title}</option>)}</optgroup>}
        <optgroup label="Contracts">{contracts.data?.items.map(c => <option key={c.id} value={`c:${c.id}`}>{c.code} · {c.supplier}</option>)}</optgroup></select></label>
      {!isContract && <label>Supplier<select value={form.supplier_id} onChange={e => setForm({...form, supplier_id: e.target.value})}><option value="">Choose…</option>{suppliers.map(s => <option key={s.supplier_id} value={s.supplier_id}>{s.supplier}</option>)}</select></label>}
      <label className="is-wide">Subject<input value={form.subject} maxLength={300} onChange={e => setForm({...form, subject: e.target.value})}/></label>
      <label className="is-wide">Message<textarea value={form.body} onChange={e => setForm({...form, body: e.target.value})}/></label></div>
    <div className="bn-actions"><Button disabled={!form.ref || !form.subject.trim() || !form.body.trim() || (!isContract && !form.supplier_id)} onClick={save}>Start thread</Button><Button variant="text" onClick={onCancel}>Cancel</Button></div>
  </section>;
}
