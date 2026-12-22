"use client";
/* Clarifications and disputes with reply deadlines (SLA), internal notes and change requests. Preview. */
import {useState} from "react";
import {FilePlus2, MessagesSquare, Send, StickyNote} from "lucide-react";
import {Button} from "@/components/ui/form";
import {StatusBadge} from "@/components/ui/display";
import {BidnetPage} from "./shell";

type Msg = {from: string; side: "buyer" | "supplier" | "internal"; at: string; text: string; files?: string[]};
type Thread = {id: string; kind: "Clarification" | "Dispute" | "Technical question"; subject: string; ref: string; supplier: string; due: string; sla: "ok" | "soon" | "overdue"; status: string; msgs: Msg[]};

const THREADS: Thread[] = [
  {id: "Q-014", kind: "Clarification", subject: "Can chafing dishes be quoted in 18/8 steel instead of 18/10?", ref: "RA-2026-0010", supplier: "Shree Hotelware Traders", due: "Reply due in 18 h", sla: "soon", status: "open", msgs: [
    {from: "Shree Hotelware Traders", side: "supplier", at: "22 Dec, 09:40", text: "Your specification says 18/10 stainless steel. 18/8 is 9% cheaper and widely used by banquet halls. May we quote it as an alternative?"},
    {from: "Anil Kumar", side: "internal", at: "22 Dec, 10:05", text: "Check with F&B whether 18/8 is acceptable for the banquet line. Answer must go to all suppliers, not only this one."}]},
  {id: "D-003", kind: "Dispute", subject: "Short delivery: 180 of 200 dinner plates received", ref: "PO-2026-0042", supplier: "Prime Kitchen Systems", due: "Reply overdue by 6 h", sla: "overdue", status: "open", msgs: [
    {from: "Priya Nair", side: "buyer", at: "20 Dec, 14:10", text: "GRN-2026-0311 shows 180 plates against 200 ordered. Please deliver the balance or issue a credit note.", files: ["GRN-2026-0311.pdf", "Photo of pallet.jpg"]},
    {from: "Prime Kitchen Systems", side: "supplier", at: "21 Dec, 11:30", text: "Our dispatch note shows 200. We are checking with the transporter; we may need to revise the delivery schedule."}]},
  {id: "Q-018", kind: "Technical question", subject: "Required voltage for the dishwasher heaters", ref: "RA-2026-0012", supplier: "Coastal Guest Care", due: "Reply due in 2 days", sla: "ok", status: "open", msgs: [
    {from: "Coastal Guest Care", side: "supplier", at: "22 Dec, 12:15", text: "Is the kitchen supply 3-phase 415 V? The 2-tank model needs it."}]},
];

export function BidnetDisputes() {
  const [threads, setThreads] = useState(THREADS);
  const [openId, setOpenId] = useState(THREADS[1].id);
  const [text, setText] = useState("");
  const [cr, setCr] = useState({open: false, change: "Revise delivery: balance 20 plates by 30 Dec; contract value unchanged"});
  const [note, setNote] = useState("");
  const t = threads.find(x => x.id === openId)!;
  function post(side: "buyer" | "internal") {
    if (!text.trim()) return;
    setThreads(threads.map(x => x.id !== t.id ? x : {...x, sla: side === "buyer" ? "ok" : x.sla, due: side === "buyer" ? "Answered · waiting for supplier" : x.due,
      msgs: [...x.msgs, {from: side === "buyer" ? "You" : "You (internal note)", side, at: "Now", text}]}));
    setText("");
  }
  return <BidnetPage title="Disputes & clarifications" intro="Questions before and during an auction, and disputes after the PO. Each thread has a reply deadline; a dispute can become a change request that creates a new contract version.">
    <div className="bn-thread">
      <section className="bn-card" aria-labelledby="bn-o"><h2 id="bn-o"><MessagesSquare aria-hidden="true"/>Open threads</h2>
        {threads.map(x => <button key={x.id} type="button" className="bn-pick" aria-pressed={x.id === openId} onClick={() => { setOpenId(x.id); setNote(""); setCr({...cr, open: false}); }}>
          <strong>#{x.id} · {x.kind}</strong><span>{x.subject}</span><small>{x.ref} · {x.supplier}</small><span className={`bn-sla is-${x.sla}`}>{x.due}</span></button>)}
      </section>
      <section className="bn-card" aria-labelledby="bn-t"><h2 id="bn-t">#{t.id} · {t.subject}</h2>
        <p className="bn-muted">{t.kind} · {t.ref} · {t.supplier} · <span className={`bn-sla is-${t.sla}`}>{t.due}</span> · <StatusBadge status={t.status}/></p>
        <div className="bn-msgs">{t.msgs.map((m, i) => <article key={i} className={`bn-msg is-${m.side}`}><header>{m.from}<small>{m.side === "internal" ? "Internal note · not shown to supplier · " : ""}{m.at}</small></header>
          <p style={{margin: 0}}>{m.text}</p>{m.files && <p className="bn-muted">Attachments: {m.files.join(", ")}</p>}</article>)}</div>
        <textarea aria-label="Reply" value={text} onChange={e => setText(e.target.value)} placeholder={t.kind === "Clarification" ? "Reply. Answers to clarifications are shared with every invited supplier." : "Reply to the supplier, or add an internal note"}/>
        <div className="bn-actions"><Button icon={Send} disabled={!text.trim()} onClick={() => post("buyer")}>Send reply</Button>
          <Button variant="secondary" icon={StickyNote} disabled={!text.trim()} onClick={() => post("internal")}>Add internal note</Button>
          {t.kind === "Dispute" && <Button variant="secondary" icon={FilePlus2} onClick={() => setCr({...cr, open: !cr.open})}>Convert to change request</Button>}</div>
        {cr.open && <div className="bn-card"><h3>Change request from #{t.id}</h3>
          <label className="bn-muted">Describe the requested change<textarea value={cr.change} onChange={e => setCr({...cr, change: e.target.value})}/></label>
          <div className="bn-actions"><Button onClick={() => { setNote(`Preview: change request CR-2026-0004 would create version 3 of CT-2026-0007 (“${cr.change}”) and restart its approval workflow.`); setCr({...cr, open: false}); }}>Create new contract version</Button></div></div>}
        {note && <p className="bn-note" role="status">{note}</p>}
      </section>
    </div>
  </BidnetPage>;
}
