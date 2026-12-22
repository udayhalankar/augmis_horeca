"use client";
/* Clarifications and disputes with reply deadlines (SLA), tags, priority, escalation, internal notes, attachments,
   reopening and change requests. */
import Link from "next/link";
import {useEffect, useMemo, useState} from "react";
import {ArrowUpRight, FilePlus2, MessageSquarePlus, MessagesSquare, Paperclip, RotateCcw, Search, Send, StickyNote, Tag, X} from "lucide-react";
import {Button} from "@/components/ui/form";
import {StatusBadge} from "@/components/ui/display";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {api} from "@/lib/api";
import {formatDateTime} from "@/lib/format";
import {BidnetPage} from "./shell";
import {deadline, useLoad, type ContractSummary, type FileRef, type Overview} from "./common";

export type Case = {id: string; code: string; kind: "clarification" | "technical" | "dispute"; subject: string; status: string; waiting_on: "buyer" | "supplier" | "nobody";
  due_at: string | null; auction_code: string | null; contract_code: string | null; contract_id: string | null; converted_to: number | null; version: number; created_at: string;
  tag: string; priority: "normal" | "high"; last_activity: string; escalated_to?: string | null; escalated_at?: string | null;
  supplier?: string; own: boolean; messages: {id: string; side: "buyer" | "supplier" | "internal"; from: string; at: string; body: string; attachments: FileRef[]}[]};
type Listing = {items: Case[]; tags: string[]; team: {user_id: string; name: string; lane: string}[]};
export const KIND: Record<Case["kind"], string> = {clarification: "Clarification", technical: "Technical question", dispute: "Dispute"};
export const TAGS = ["Pricing", "Specification", "Delivery", "Quality", "Legal", "Payment", "Other"];
const SORTS = {due: "Reply deadline", activity: "Latest activity", priority: "Priority first", created: "Newest first"} as const;

export function waitingText(c: Case, viewer: "buyer" | "supplier") {
  if (c.status !== "open") return c.status === "converted" ? `Became a change request (version ${c.converted_to})` : "Closed";
  const d = deadline(c.due_at);
  const mine = c.waiting_on === viewer;
  return {text: mine ? `Reply ${d.text.toLowerCase()}` : `Waiting for the ${viewer === "buyer" ? "supplier" : "buyer"} · ${d.text.toLowerCase()}`, tone: mine ? d.tone : "ok" as const};
}

const time = (v: string | null | undefined, empty: number) => v ? new Date(v).getTime() : empty;

/** Search, filter by tag and sort the threads on the page (the server returns at most 200). */
export function useThreads(items: Case[]) {
  const [query, setQuery] = useState("");
  const [tag, setTag] = useState("");
  const [sort, setSort] = useState<keyof typeof SORTS>("due");
  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return items.filter(c => (!tag || c.tag === tag) && (!q || [c.code, c.subject, c.supplier, c.auction_code, c.contract_code, ...c.messages.map(m => m.body)].some(x => x?.toLowerCase().includes(q))))
      .sort((a, b) => sort === "activity" ? time(b.last_activity, 0) - time(a.last_activity, 0)
        : sort === "created" ? time(b.created_at, 0) - time(a.created_at, 0)
        : sort === "priority" ? Number(b.priority === "high") - Number(a.priority === "high") || time(a.due_at, Infinity) - time(b.due_at, Infinity)
        : time(a.due_at, Infinity) - time(b.due_at, Infinity));
  }, [items, query, tag, sort]);
  const controls = <div className="bn-actions">
    <label className="bn-muted" style={{display: "flex", alignItems: "center", gap: 4}}><Search aria-hidden="true" style={{width: 15}}/><input aria-label="Search threads" value={query} onChange={e => setQuery(e.target.value)} placeholder="Search code, subject, supplier, messages"/></label>
    <select aria-label="Tag" value={tag} onChange={e => setTag(e.target.value)}><option value="">All tags</option>{TAGS.map(t => <option key={t}>{t}</option>)}</select>
    <select aria-label="Sort" value={sort} onChange={e => setSort(e.target.value as keyof typeof SORTS)}>{Object.entries(SORTS).map(([k, l]) => <option key={k} value={k}>Sort: {l}</option>)}</select></div>;
  return {shown, controls};
}

export function Thread({c, viewer}: {c: Case; viewer: "buyer" | "supplier"}) {
  const base = viewer === "buyer" ? `/api/bidnet/cases/${c.id}/files` : `/api/supplier/bidnet/cases/${c.id}/files`;
  return <div className="bn-msgs">{c.messages.map(m => <article key={m.id} className={`bn-msg is-${m.side}`}><header>{m.from}<small>{m.side === "internal" ? "Internal note · not shown to supplier · " : ""}{formatDateTime(m.at)}</small></header>
    <p style={{margin: 0, whiteSpace: "pre-wrap"}}>{m.body}</p>
    {!!m.attachments?.length && <p className="bn-muted" style={{margin: "4px 0 0"}}><Paperclip aria-hidden="true" style={{width: 13}}/> {m.attachments.map((f, i) => <span key={f.id}>{i ? ", " : ""}<a href={`${base}/${f.id}`}>{f.filename}</a></span>)}</p>}</article>)}
    {viewer === "supplier" && !c.own && <p className="bn-muted">Asked by another supplier; the buyer&apos;s answer is shared with every invited supplier.</p>}</div>;
}

export function Badges({c}: {c: Case}) {
  return <>{c.priority === "high" && <span className="bn-sla is-overdue">High priority</span>} {c.tag && <span className="bn-chip"><Tag aria-hidden="true" style={{width: 12}}/>{c.tag}</span>}</>;
}

export const messageForm = (version: number, body: string, files: File[], internal = false) => {
  const form = new FormData(); form.append("version", String(version)); form.append("body", body);
  if (internal) form.append("internal", "true");
  files.forEach(f => form.append("files", f));
  return form;
};

/** A reply box with optional attachments (up to 5 files, 10 MB each). */
export function Reply({placeholder, busy, onSend, internal}: {placeholder: string; busy: boolean; onSend: (text: string, files: File[], internal: boolean) => Promise<boolean>; internal?: boolean}) {
  const [text, setText] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const send = async (asNote: boolean) => { if (await onSend(text, files, asNote)) { setText(""); setFiles([]); } };
  return <>
    <textarea aria-label="Reply" value={text} onChange={e => setText(e.target.value)} placeholder={placeholder}/>
    <label className="bn-muted"><Paperclip aria-hidden="true" style={{width: 14}}/> Attach files (up to 5, 10 MB each)<input type="file" multiple onChange={e => setFiles(Array.from(e.target.files ?? []).slice(0, 5))}/></label>
    <div className="bn-actions"><Button icon={Send} disabled={busy || !text.trim()} onClick={() => send(false)}>Send reply</Button>
      {internal && <Button variant="secondary" icon={StickyNote} disabled={busy || !text.trim()} onClick={() => send(true)}>Add internal note</Button>}</div>
  </>;
}

export function BidnetDisputes({caseId}: {caseId?: string}) {
  const [status, setStatus] = useState("open");
  const {data, error, setError, reload} = useLoad<Listing>(`/bidnet/cases?status=${status}`);
  const [openId, setOpenId] = useState(caseId);
  const [creating, setCreating] = useState(false);
  const {shown, controls} = useThreads(data?.items ?? []);
  const t = shown.find(x => x.id === openId) ?? shown[0];
  return <BidnetPage title="Disputes & clarifications" intro="Questions before and during an auction, and disputes after the PO. Each thread has a reply deadline; a dispute on a contract can become a change request that creates a new contract version.">
    <ErrorMessage error={error}/>
    <div className="bn-actions"><select aria-label="Show" value={status} onChange={e => setStatus(e.target.value)}><option value="open">Open threads</option><option value="closed">Closed</option><option value="converted">Became change requests</option><option value="">All</option></select>
      <Button variant="secondary" icon={MessageSquarePlus} onClick={() => setCreating(!creating)}>New thread</Button></div>
    {controls}
    {creating && <NewThread onDone={(c) => { setCreating(false); setStatus("open"); setOpenId(c.id); reload(); }} onCancel={() => setCreating(false)}/>}
    <div className="bn-thread">
      <section className="bn-card" aria-labelledby="bn-o"><h2 id="bn-o"><MessagesSquare aria-hidden="true"/>Threads · {shown.length}</h2>
        {data && !shown.length && <p className="bn-muted">Nothing here.</p>}
        {shown.map(x => { const w = waitingText(x, "buyer"); return <button key={x.id} type="button" className="bn-pick" aria-pressed={x.id === t?.id} onClick={() => setOpenId(x.id)}>
          <strong>#{x.code} · {KIND[x.kind]}</strong><span>{x.subject}</span><small>{x.contract_code ?? x.auction_code} · {x.supplier}</small>
          <span><Badges c={x}/></span>
          {typeof w === "string" ? <span className="bn-muted">{w}</span> : <span className={`bn-sla is-${w.tone}`}>{w.text}</span>}</button>; })}
      </section>
      {t ? <Detail key={t.id + t.version} c={t} team={data?.team ?? []} onChanged={reload} onError={setError}/> : <section className="bn-card"><p className="bn-muted">Choose a thread.</p></section>}
    </div>
  </BidnetPage>;
}

function Detail({c, team, onChanged, onError}: {c: Case; team: Listing["team"]; onChanged: () => void; onError: (e: unknown) => void}) {
  const [panel, setPanel] = useState<"" | "change" | "escalate" | "reopen">("");
  const [text, setText] = useState("");
  const [to, setTo] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const w = waitingText(c, "buyer");
  async function run(path: string, body: object | FormData, done: string) {
    setBusy(true);
    try {
      await api.request(`/bidnet/cases/${c.id}/${path}`, "POST", body instanceof FormData ? body : {version: c.version, ...body});
      setText(""); setPanel(""); setNote(done); onChanged(); return true;
    } catch (e) { onError(e); return false; } finally { setBusy(false); }
  }
  const open = (p: typeof panel) => { setPanel(panel === p ? "" : p); setText(""); };
  return <section className="bn-card" aria-labelledby="bn-t"><h2 id="bn-t">#{c.code} · {c.subject}</h2>
    <p className="bn-muted">{KIND[c.kind]} · {c.contract_code ? <Link href={`/bidnet/contracts?id=${c.contract_id}`}>{c.contract_code}</Link> : c.auction_code} · {c.supplier} · {typeof w === "string" ? w : <span className={`bn-sla is-${w.tone}`}>{w.text}</span>} · <StatusBadge status={c.status}/> <Badges c={c}/></p>
    {c.escalated_to && <p className="bn-muted">Escalated to {c.escalated_to} · {formatDateTime(c.escalated_at)}</p>}
    <div className="bn-actions">
      <label className="bn-muted">Tag <select aria-label="Tag" disabled={busy} value={c.tag} onChange={e => run("tag", {tag: e.target.value, priority: c.priority}, "Tag updated.")}><option value="">None</option>{TAGS.map(x => <option key={x}>{x}</option>)}</select></label>
      <label className="bn-muted">Priority <select aria-label="Priority" disabled={busy} value={c.priority} onChange={e => run("tag", {tag: c.tag, priority: e.target.value}, "Priority updated.")}><option value="normal">Normal</option><option value="high">High</option></select></label></div>
    <Thread c={c} viewer="buyer"/>
    {c.status === "open" && <>
      <Reply busy={busy} internal placeholder={c.kind === "clarification" ? "Reply. Answers to clarifications are shared with every invited supplier." : "Reply to the supplier, or add an internal note"}
        onSend={(body, files, internal) => run("messages", messageForm(c.version, body, files, internal), internal ? "Internal note added." : "Reply sent.")}/>
      <div className="bn-actions">
        <Button variant="secondary" icon={ArrowUpRight} onClick={() => open("escalate")}>Escalate</Button>
        {c.kind === "dispute" && c.contract_id && <Button variant="secondary" icon={FilePlus2} onClick={() => open("change")}>Convert to change request</Button>}
        <Button variant="text" icon={X} disabled={busy} onClick={() => run("close", {}, "Thread closed.")}>Close thread</Button></div>
      {panel === "escalate" && <div className="bn-card"><h3>Escalate #{c.code}</h3>
        <div className="bn-form"><label>To<select value={to} onChange={e => setTo(e.target.value)}><option value="">Choose a team member…</option>{team.map(m => <option key={m.user_id} value={m.user_id}>{m.name} · {m.lane}</option>)}</select></label>
          <label className="is-wide">Note for them (internal)<textarea value={text} onChange={e => setText(e.target.value)} placeholder="What you need from them"/></label></div>
        <p className="bn-muted">The thread becomes high priority and they get a notification. The supplier does not see the escalation.</p>
        <div className="bn-actions"><Button disabled={busy || !to || text.trim().length < 5} onClick={() => run("escalate", {user_id: to, note: text}, "Escalated.")}>Escalate</Button></div></div>}
      {panel === "change" && <div className="bn-card"><h3>Change request from #{c.code}</h3>
        <label className="bn-muted">Describe the requested change<textarea value={text} onChange={e => setText(e.target.value)} placeholder="e.g. Deliver the balance 20 plates by 30 Dec; contract value unchanged"/></label>
        <div className="bn-actions"><Button disabled={busy || text.trim().length < 10} onClick={() => run("change-request", {change: text}, `A new version of ${c.contract_code} was created as a draft. Edit it in POs & contracts and submit it for approval.`)}>Create new contract version</Button></div></div>}</>}
    {c.status === "closed" && <><div className="bn-actions"><Button variant="secondary" icon={RotateCcw} onClick={() => open("reopen")}>Reopen</Button></div>
      {panel === "reopen" && <div className="bn-card"><label className="bn-muted">Why is it reopened? (the supplier sees this; at least 10 characters)<textarea value={text} onChange={e => setText(e.target.value)}/></label>
        <div className="bn-actions"><Button disabled={busy || text.trim().length < 10} onClick={() => run("reopen", {reason: text}, "Thread reopened.")}>Reopen thread</Button></div></div>}</>}
    {note && <p className="bn-note" role="status">{note}</p>}
  </section>;
}

function NewThread({onDone, onCancel}: {onDone: (c: Case) => void; onCancel: () => void}) {
  const overview = useLoad<Overview>("/bidnet/overview");
  const contracts = useLoad<{items: ContractSummary[]}>("/bidnet/contracts");
  const [form, setForm] = useState({kind: "clarification" as Case["kind"], ref: "", supplier_id: "", subject: "", body: "", tag: ""});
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
      const body = {kind: form.kind, subject: form.subject, body: form.body, tag: form.tag, ...(isContract ? {contract_id: form.ref.slice(2)} : {auction_id: form.ref.slice(2), supplier_id: form.supplier_id})};
      onDone(await api.request<Case>("/bidnet/cases", "POST", body));
    } catch (e) { setError(e); }
  }
  return <section className="bn-card"><h2><MessageSquarePlus aria-hidden="true"/>New thread</h2>
    <ErrorMessage error={error}/>
    <div className="bn-form">
      <label>Type<select value={form.kind} onChange={e => setForm({...form, kind: e.target.value as Case["kind"], ref: ""})}>{Object.entries(KIND).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
      <label>Tag<select value={form.tag} onChange={e => setForm({...form, tag: e.target.value})}><option value="">None</option>{TAGS.map(t => <option key={t}>{t}</option>)}</select></label>
      <label>About<select value={form.ref} onChange={e => setForm({...form, ref: e.target.value, supplier_id: ""})}><option value="">Choose…</option>
        {form.kind !== "dispute" && <optgroup label="Auctions">{overview.data?.auctions.map(a => <option key={a.id} value={`a:${a.id}`}>{a.code} · {a.title}</option>)}</optgroup>}
        <optgroup label="Contracts">{contracts.data?.items.map(c => <option key={c.id} value={`c:${c.id}`}>{c.code} · {c.supplier}</option>)}</optgroup></select></label>
      {!isContract && <label>Supplier<select value={form.supplier_id} onChange={e => setForm({...form, supplier_id: e.target.value})}><option value="">Choose…</option>{suppliers.map(s => <option key={s.supplier_id} value={s.supplier_id}>{s.supplier}</option>)}</select></label>}
      <label className="is-wide">Subject<input value={form.subject} maxLength={300} onChange={e => setForm({...form, subject: e.target.value})}/></label>
      <label className="is-wide">Message<textarea value={form.body} onChange={e => setForm({...form, body: e.target.value})}/></label></div>
    <div className="bn-actions"><Button disabled={!form.ref || !form.subject.trim() || !form.body.trim() || (!isContract && !form.supplier_id)} onClick={save}>Start thread</Button><Button variant="text" onClick={onCancel}>Cancel</Button></div>
  </section>;
}
