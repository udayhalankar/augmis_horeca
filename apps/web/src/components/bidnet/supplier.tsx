"use client";
/* Supplier side of BIDNET: the supplier's dashboard (invitations, auctions, results, tasks, questions and disputes)
   and accepting or rejecting a contract / PO. */
import Link from "next/link";
import {useState} from "react";
import {BellRing, CheckCircle2, ClipboardCheck, FileDown, Gavel, History, Mail, MessageSquarePlus, MessagesSquare, Send, Trophy, Upload} from "lucide-react";
import {Button} from "@/components/ui/form";
import {StatusBadge} from "@/components/ui/display";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {api} from "@/lib/api";
import {formatDateTime} from "@/lib/format";
import {BidnetPage} from "./shell";
import {CONTRACT_STATUS, deadline, inr2, num, useLoad, type ContractSummary, type Line, type Terms} from "./common";
import {KIND, Thread, waitingText, type Case} from "./disputes";

type Home = {supplier: string; invitations: {auction_id: string; code: string; title: string; status: string; qualification: string}[];
  auctions: {auction_id: string; code: string; title: string; phase: string; closes_at: string | null}[];
  results: {auction_id: string; code: string; title: string; outcome: "won" | "lost" | "pending"}[];
  tasks: {kind: "contract" | "case"; id: string; text: string; due_at: string | null}[]; contracts: ContractSummary[]};

export function BidnetSupplierHome() {
  const {data, error} = useLoad<Home>("/supplier/bidnet/overview");
  return <BidnetPage side="supplier" back={false} title="BIDNET" intro={data ? `${data.supplier}: invitations, auctions, results, contracts to answer, and your questions to the buyer.` : "Loading…"}>
    <ErrorMessage error={error}/>
    {data && <div className="bn-grid">
      <section className="bn-card" aria-labelledby="sd-i"><h2 id="sd-i"><Mail aria-hidden="true"/>Invitations</h2>
        {!data.invitations.length && <p className="bn-muted">No open invitations.</p>}
        <ul className="bn-list">{data.invitations.map(i => <li key={i.auction_id}><span><strong>{i.title}</strong><small>{i.code} · qualification {i.qualification}</small></span><Link href="/supplier/auctions">Review</Link></li>)}</ul></section>
      <section className="bn-card" aria-labelledby="sd-l"><h2 id="sd-l"><Gavel aria-hidden="true"/>Live and upcoming auctions</h2>
        {!data.auctions.length && <p className="bn-muted">None right now.</p>}
        <ul className="bn-list">{data.auctions.map(a => <li key={a.auction_id}><span><strong>{a.code} · {a.title}</strong><small>{a.phase === "live" ? "Live" : "Upcoming"}{a.closes_at ? ` · closes ${formatDateTime(a.closes_at)}` : ""}</small></span>
          <Link className={a.phase === "live" ? "button-primary" : undefined} href="/supplier/auctions">{a.phase === "live" ? "Bid now" : "Open"}</Link></li>)}</ul></section>
      <section className="bn-card" aria-labelledby="sd-r"><h2 id="sd-r"><Trophy aria-hidden="true"/>Results</h2>
        {!data.results.length && <p className="bn-muted">No results yet.</p>}
        <ul className="bn-list">{data.results.map(r => <li key={r.auction_id}><span><strong>{r.title}</strong><small>{r.code}</small></span>
          {r.outcome === "won" ? <StatusBadge status="won" tone="success">Won</StatusBadge> : r.outcome === "lost" ? <StatusBadge status="lost" tone="neutral">Not selected</StatusBadge> : <StatusBadge status="pending">Award pending</StatusBadge>}</li>)}</ul></section>
      <section className="bn-card" aria-labelledby="sd-t"><h2 id="sd-t"><BellRing aria-hidden="true"/>Tasks</h2>
        {!data.tasks.length && <p className="bn-muted">Nothing to do.</p>}
        <ul className="bn-list">{data.tasks.map(t => { const d = deadline(t.due_at); return <li key={t.id}><span>{t.kind === "contract" ? <Link href={`/bidnet/supplier/po?id=${t.id}`}>{t.text}</Link> : <a href="#sd-q">{t.text}</a>}</span>
          <span className={`bn-sla is-${d.tone}`}>{d.text}</span></li>; })}</ul>
        {!!data.contracts.length && <><h3 className="bn-muted">Contracts</h3><ul className="bn-list">{data.contracts.map(c => <li key={c.id}><span><Link href={`/bidnet/supplier/po?id=${c.id}`}>{c.code}</Link><small>{c.auction_title} · {inr2(c.subtotal)}</small></span>
          <StatusBadge status={c.status}>{CONTRACT_STATUS[c.status]}</StatusBadge></li>)}</ul></>}</section>
    </div>}
    {data && <SupplierCases home={data}/>}
  </BidnetPage>;
}

function SupplierCases({home}: {home: Home}) {
  const {data, error, setError, reload} = useLoad<{items: Case[]}>("/supplier/bidnet/cases");
  const [openId, setOpenId] = useState<string>();
  const [form, setForm] = useState<{kind: Case["kind"]; ref: string; subject: string; body: string} | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const items = data?.items ?? [];
  const t = items.find(x => x.id === openId) ?? items[0];
  const refs = [...home.invitations, ...home.auctions, ...home.results].reduce<Record<string, string>>((m, a) => ({...m, [`a:${a.auction_id}`]: `${a.code} · ${a.title}`}), {});
  home.contracts.forEach(c => { refs[`c:${c.id}`] = `${c.code} · ${c.auction_title}`; });
  async function run(fn: () => Promise<Case>) {
    setBusy(true);
    try { const c = await fn(); setOpenId(c.id); setText(""); setForm(null); reload(); } catch (e) { setError(e); } finally { setBusy(false); }
  }
  return <section className="bn-card" id="sd-q" aria-labelledby="sd-qh"><h2 id="sd-qh"><MessagesSquare aria-hidden="true"/>Questions and disputes</h2>
    <ErrorMessage error={error}/>
    <div className="bn-actions"><Button variant="secondary" icon={MessageSquarePlus} onClick={() => setForm(form ? null : {kind: "clarification", ref: "", subject: "", body: ""})}>Ask the buyer</Button></div>
    {form && <div className="bn-form">
      <label>Type<select value={form.kind} onChange={e => setForm({...form, kind: e.target.value as Case["kind"], ref: ""})}>{Object.entries(KIND).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
      <label>About<select value={form.ref} onChange={e => setForm({...form, ref: e.target.value})}><option value="">Choose…</option>
        {Object.entries(refs).filter(([k]) => form.kind === "dispute" ? k.startsWith("c:") : true).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
      <label className="is-wide">Subject<input value={form.subject} maxLength={300} onChange={e => setForm({...form, subject: e.target.value})}/></label>
      <label className="is-wide">Message<textarea value={form.body} onChange={e => setForm({...form, body: e.target.value})}/></label>
      <div className="bn-actions"><Button disabled={busy || !form.ref || !form.subject.trim() || !form.body.trim()} onClick={() => run(() => api.request<Case>("/supplier/bidnet/cases", "POST",
        {kind: form.kind, subject: form.subject, body: form.body, ...(form.ref.startsWith("c:") ? {contract_id: form.ref.slice(2)} : {auction_id: form.ref.slice(2)})}))}>Send</Button></div></div>}
    {data && !items.length && <p className="bn-muted">No questions or disputes yet. Clarifications answered for all suppliers of your auctions also appear here.</p>}
    {!!items.length && <div className="bn-thread">
      <div>{items.map(x => { const w = waitingText(x, "supplier"); return <button key={x.id} type="button" className="bn-pick" aria-pressed={x.id === t?.id} onClick={() => setOpenId(x.id)}>
        <strong>#{x.code} · {KIND[x.kind]}</strong><span>{x.subject}</span><small>{x.contract_code ?? x.auction_code}</small>
        {typeof w === "string" ? <span className="bn-muted">{w}</span> : <span className={`bn-sla is-${w.tone}`}>{w.text}</span>}</button>; })}</div>
      {t && <div><h3>#{t.code} · {t.subject}</h3><Thread c={t} viewer="supplier"/>
        {t.own && t.status === "open" && <><textarea aria-label="Reply" value={text} onChange={e => setText(e.target.value)} placeholder="Reply to the buyer"/>
          <div className="bn-actions"><Button icon={Send} disabled={busy || !text.trim()} onClick={() => run(() => api.request<Case>(`/supplier/bidnet/cases/${t.id}/messages`, "POST", {version: t.version, body: text}))}>Send reply</Button></div></>}</div>}
    </div>}
  </section>;
}

type SupplierContract = {id: string; code: string; status: string; version: number; auction_code: string; auction_title: string; purchase_order_code: string | null; buyer: string;
  terms: Terms; lines: Line[]; subtotal: string; tax: string; total: string; respond_by: string | null; history: {at: string; text: string}[]; decision?: string; signed_copy: {filename: string} | null};

export function BidnetSupplierPo({contractId}: {contractId?: string}) {
  const {data, setData, error, setError} = useLoad<SupplierContract>(contractId ? `/supplier/bidnet/contracts/${contractId}` : null);
  const [answer, setAnswer] = useState<"accept" | "reject" | "">("");
  const [comments, setComments] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  if (!contractId) return <BidnetPage side="supplier" title="Supplier acceptance" intro="Open a contract from your BIDNET tasks."><Link href="/bidnet/supplier">Go to BIDNET →</Link></BidnetPage>;
  if (!data) return <BidnetPage side="supplier" title="Supplier acceptance" intro="Loading…"><ErrorMessage error={error}/></BidnetPage>;
  const ready = answer === "accept" ? !!file : answer === "reject" ? comments.trim().length >= 10 : false;
  const due = deadline(data.respond_by);
  async function send() {
    if (!data) return;
    setBusy(true); setError(null);
    const form = new FormData(); form.append("decision", answer); form.append("version", String(data.version)); form.append("comments", comments);
    if (answer === "accept" && file) form.append("file", file);
    try { setData(await api.request<SupplierContract>(`/supplier/bidnet/contracts/${data.id}/respond`, "POST", form)); } catch (e) { setError(e); } finally { setBusy(false); }
  }
  return <BidnetPage side="supplier" title="Supplier acceptance" intro="Accept the contract and purchase order with the signed copy, or reject it with a reason.">
    <ErrorMessage error={error}/>
    <div className="bn-grid-2">
      <section className="bn-card" aria-labelledby="sa-po"><h2 id="sa-po"><ClipboardCheck aria-hidden="true"/>{data.code}{data.purchase_order_code ? ` · ${data.purchase_order_code}` : ""}</h2>
        <ul className="bn-list"><li><span>Buyer</span><strong>{data.buyer}</strong></li><li><span>From auction</span><strong>{data.auction_code} · {data.auction_title}</strong></li>
          <li><span>Deliver to</span><strong>{data.terms.deliver_to}</strong></li><li><span>Delivery</span><strong>{data.terms.delivery}</strong></li>
          <li><span>Payment terms</span><strong>{data.terms.payment}</strong></li>{data.terms.warranty && <li><span>Warranty</span><strong>{data.terms.warranty}</strong></li>}
          <li><span>Total excl. GST</span><strong>{inr2(data.subtotal)}</strong></li><li><span>GST</span><strong>{inr2(data.tax)}</strong></li><li><span>Total</span><strong>{inr2(data.total)}</strong></li>
          {data.status === "sent" && data.respond_by && <li><span>Respond by</span><strong className={`bn-sla is-${due.tone}`}>{formatDateTime(data.respond_by)}</strong></li>}</ul>
        <div className="bn-scroll"><table className="bn-table"><thead><tr><th>Item</th><th className="num">Qty</th><th className="num">Unit</th><th className="num">Total</th></tr></thead>
          <tbody>{data.lines.map(l => <tr key={l.source_line_id}><td>{l.item}</td><td className="num">{num(l.quantity).toLocaleString("en-IN")} {l.uom}</td><td className="num">{inr2(l.unit_price)}</td><td className="num">{inr2(num(l.quantity) * num(l.unit_price))}</td></tr>)}</tbody></table></div>
        <p className="bn-muted"><FileDown aria-hidden="true" style={{width: 14}}/> Print this page for your records{data.signed_copy ? "" : "; sign it and attach the signed copy to accept"}.</p>
      </section>
      <section className="bn-card" aria-labelledby="sa-r"><h2 id="sa-r"><CheckCircle2 aria-hidden="true"/>Your response</h2>
        {data.status !== "sent" ? <p className="bn-note" role="status">{data.status === "accepted" ? "You accepted this contract." : "You rejected this contract."} The buyer has been told.
          {data.signed_copy && <> <a href={`/api/supplier/bidnet/contracts/${data.id}/signed`}>Signed copy: {data.signed_copy.filename}</a></>}</p> : <>
          <div className="bn-actions" role="radiogroup" aria-label="Accept or reject">
            <label><input type="radio" name="po-answer" checked={answer === "accept"} onChange={() => setAnswer("accept")}/> Accept</label>
            <label><input type="radio" name="po-answer" checked={answer === "reject"} onChange={() => setAnswer("reject")}/> Reject</label></div>
          <label className="bn-muted">Comments / exceptions{answer === "reject" ? " (required, at least 10 characters)" : ""}<textarea value={comments} onChange={e => setComments(e.target.value)} placeholder="e.g. delivery in two lots"/></label>
          {answer === "accept" && <label className="bn-muted"><Upload aria-hidden="true" style={{width: 14}}/> Signed copy (PDF or image, up to 10 MB)<input type="file" accept=".pdf,.jpg,.jpeg,.png" onChange={e => setFile(e.target.files?.[0] ?? null)}/></label>}
          <div className="bn-actions"><Button disabled={busy || !ready} onClick={send}>Confirm response</Button></div></>}
        <h3 className="bn-muted" style={{display: "flex", gap: 6, alignItems: "center"}}><History aria-hidden="true" style={{width: 16}}/>Response history</h3>
        <ul className="bn-list">{data.history.map((h, i) => <li key={i}><span>{h.text}</span><small>{formatDateTime(h.at)}</small></li>)}</ul>
      </section>
    </div>
  </BidnetPage>;
}
