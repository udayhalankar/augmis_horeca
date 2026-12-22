"use client";
/* Contract approval: stages from the approval chain, approve / reject / request changes with comments,
   version history and version compare. */
import Link from "next/link";
import {useState} from "react";
import {GitCompare, History, ListChecks, MessageSquare} from "lucide-react";
import {Button} from "@/components/ui/form";
import {StatusBadge} from "@/components/ui/display";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {api} from "@/lib/api";
import {formatDateTime} from "@/lib/format";
import {BidnetPage} from "./shell";
import {CONTRACT_STATUS, STAGE_RULE, inr, inr2, num, useLoad, type Contract, type ContractSummary, type Version} from "./common";

const STATE_LABEL: Record<string, string> = {approved: "Approved", current: "Now", waiting: "Waiting", rejected: "Not approved", changes_requested: "Changes asked", skipped: "Not needed"};
const STEP_CLASS: Record<string, string> = {approved: "done", current: "current", waiting: "waiting", rejected: "rejected", changes_requested: "rejected", skipped: "waiting"};

export function BidnetContractApproval({contractId}: {contractId?: string}) {
  if (!contractId) return <Pending/>;
  return <Approval id={contractId}/>;
}

function Pending() {
  const {data, error} = useLoad<{items: ContractSummary[]}>("/bidnet/contracts");
  const rows = (data?.items ?? []).filter(c => c.status !== "draft");
  return <BidnetPage title="Contract approval workflow" intro="Contracts in approval come first. Open one to see its stages, decide your step, and compare versions.">
    <ErrorMessage error={error}/>
    <section className="bn-card"><h2><ListChecks aria-hidden="true"/>Contracts</h2>
      {data && !rows.length && <p className="bn-muted">No contract has been submitted for approval yet.</p>}
      <ul className="bn-list">{rows.sort((a, b) => Number(b.status === "pending_approval") - Number(a.status === "pending_approval")).map(c => <li key={c.id}>
        <span><strong>{c.code} · {c.supplier}</strong><small>{c.auction_code} · {inr(c.subtotal)} · version {c.current}</small></span>
        <span className="bn-actions"><StatusBadge status={c.status}>{CONTRACT_STATUS[c.status]}</StatusBadge><Link href={`/bidnet/contracts/approval?id=${c.id}`}>Open</Link></span></li>)}</ul>
    </section>
  </BidnetPage>;
}

function terms(v: Version): Record<string, string> {
  return {"Document type": v.terms.doc_type ?? "contract", "Delivery terms": v.terms.delivery_terms ?? "—",
    "Scope": v.terms.scope || "—", "Terms and conditions": v.terms.conditions ? `${v.terms.conditions.slice(0, 120)}${v.terms.conditions.length > 120 ? "…" : ""}` : "—",
    "Payment": v.terms.payment, "Delivery": v.terms.delivery, "Warranty": v.terms.warranty || "—", "Deliver to": v.terms.deliver_to, "Effective date": v.terms.effective_on,
    "Freight": inr2(v.terms.freight), "Other charges": inr2(v.terms.other_charges), ...Object.fromEntries(v.lines.map(l => [`${l.extra ? "Extra · " : ""}${l.item} (${l.quantity} ${l.uom})`, inr2(l.unit_price)])),
    "Subtotal": inr2(v.subtotal), "Total incl. GST": inr2(v.total)};
}

function Approval({id}: {id: string}) {
  const {data, setData, error, setError} = useLoad<Contract>(`/bidnet/contracts/${id}`);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [pair, setPair] = useState<[number, number] | null>(null);
  if (!data) return <BidnetPage title="Contract approval workflow" intro="Loading…"><ErrorMessage error={error}/></BidnetPage>;
  const steps = data.steps.filter(s => s.number === data.current);
  const earlier = data.steps.filter(s => s.number !== data.current && s.state !== "waiting" && s.state !== "skipped");
  const needsComment = comment.trim().length < 5;
  const cur = data.versions.find(v => v.number === data.current);
  const extras = cur?.lines.filter(l => l.extra) ?? [];
  async function act(action: "approve" | "reject" | "changes") {
    if (!data?.my_step) return;
    setBusy(true); setError(null);
    try { setData(await api.request<Contract>(`/bidnet/contracts/${id}/decision`, "POST", {version: data.version, step_id: data.my_step.id, action, comment})); setComment(""); }
    catch (e) { setError(e); } finally { setBusy(false); }
  }
  const versions = data.versions;
  const [x, y] = pair ?? [Math.max(1, versions.length - 1), versions.length];
  const a = versions.find(v => v.number === x) ?? versions[0], b = versions.find(v => v.number === y) ?? versions[versions.length - 1];
  const ta = terms(a), tb = terms(b);
  const keys = [...new Set([...Object.keys(ta), ...Object.keys(tb)])];
  return <BidnetPage title="Contract approval workflow" intro={`${data.code} · ${data.purchase_order_code ?? "no PO"} · ${data.supplier} · ${data.auction_title} · ${inr(data.subtotal)} (excl. GST).`}>
    <ErrorMessage error={error}/>
    <div className="bn-grid-2">
      <section className="bn-card" aria-labelledby="bn-s"><h2 id="bn-s"><ListChecks aria-hidden="true"/>Approval status · version {data.current}</h2>
        <p className="bn-muted"><StatusBadge status={data.status}>{CONTRACT_STATUS[data.status]}</StatusBadge>{data.chain_name ? ` · chain: ${data.chain_name}` : ""}</p>
        {!steps.length && <p className="bn-muted">This version has not been submitted for approval. <Link href={`/bidnet/contracts?id=${id}`}>Open the draft →</Link></p>}
        <ol className="bn-steps">{steps.map(s => <li key={s.id} className={`bn-step is-${STEP_CLASS[s.state]}`}><span><strong>Stage {s.stage} · {s.name}</strong>
          {steps.filter(o => o.stage === s.stage).length > 1 && <small>In parallel · {STAGE_RULE(steps.find(o => o.stage === s.stage)!, steps.filter(o => o.stage === s.stage).length)}</small>}
          <small>{s.assignee ? `Named approver: ${s.assignee}` : `${s.lane} lane`}{s.mandatory ? " · mandatory" : ""} · {s.kind === "approval" ? "approval (limit applies)" : "review"}{s.decided_by ? ` · ${s.decided_by} · ${formatDateTime(s.decided_at)}` : ""}</small>{s.decided_by && s.comment && <small>“{s.comment}”</small>}</span>
          <span className="bn-muted">{STATE_LABEL[s.state]}</span></li>)}</ol>
      </section>
      <section className="bn-card" aria-labelledby="bn-a"><h2 id="bn-a"><MessageSquare aria-hidden="true"/>Review actions</h2>
        {data.my_step ? <><p className="bn-muted">Deciding {data.my_step.name} ({data.my_step.lane}).</p>
          <textarea aria-label="Reviewer comments" value={comment} onChange={e => setComment(e.target.value)} placeholder="Comments (required to reject or ask for changes)"/>
          <div className="bn-actions"><Button disabled={busy} onClick={() => act("approve")}>Approve</Button><Button variant="danger" disabled={busy || needsComment} onClick={() => act("reject")}>Reject with reason</Button>
            <Button variant="secondary" disabled={busy || needsComment} onClick={() => act("changes")}>Request changes</Button></div></>
          : <p className="bn-note" role="status">{data.status === "pending_approval" ? (data.why_not || "Waiting for another approver.")
            : data.status === "approved" ? "All approvals are in: the contract can be sent to the supplier from POs & contracts."
            : data.status === "changes_requested" || data.status === "rejected" ? "Sent back. Editing it creates a new version, which goes through approval again." : CONTRACT_STATUS[data.status]}</p>}
        <p className="bn-muted">The person who drafted the contract cannot approve it, and one person decides at most one step of a version. A named step can only be decided by that person; a stage with “at least N” moves on once N approve and every mandatory step has approved.</p>
        <Link href={`/bidnet/contracts/print?id=${id}`} target="_blank">Print / PDF →</Link>
        <Link href={`/bidnet/contracts?id=${id}`}>Open the contract →</Link>
      </section>
    </div>
    {cur && (extras.length > 0 || num(cur.terms.discount) > 0 || cur.change_reason) && <section className="bn-card" aria-labelledby="bn-x"><h2 id="bn-x"><ListChecks aria-hidden="true"/>What differs from the winning bid</h2>
      <ul className="bn-list"><li><span>Winning bid (delivered, excl. GST)</span><strong>{inr2(data.award_amount)}</strong></li>
        <li><span>Awarded items in this version (before discount)</span><strong>{inr2(cur.awarded_value)}</strong></li>
        {extras.length > 0 && <li><span className="bn-sla is-soon">{extras.length} extra item{extras.length > 1 ? "s" : ""} not in the auction: {extras.map(l => l.item).join(", ")}</span><strong>{inr2(cur.extra_value)}</strong></li>}
        {num(cur.terms.discount) > 0 && <li><span>Discount</span><strong>−{inr2(cur.terms.discount)}</strong></li>}
        {cur.change_reason && <li><span>Reason given</span><span>{cur.change_reason}</span></li>}</ul></section>}
    <section className="bn-card" aria-labelledby="bn-v"><h2 id="bn-v"><History aria-hidden="true"/>Version history</h2>
      <ul className="bn-list">{[...versions].reverse().map(v => <li key={v.number}><span><strong>Version {v.number} · {v.label}</strong><small>{v.created_by} · {formatDateTime(v.created_at)} · {inr(v.subtotal)}{v.change_reason ? ` · reason: ${v.change_reason}` : ""}</small></span></li>)}</ul>
      {!!earlier.length && <><h3 className="bn-muted">Decisions on earlier versions</h3>
        <ul className="bn-list">{earlier.map(s => <li key={s.id}><span>Version {s.number} · {s.name}: {STATE_LABEL[s.state]}{s.decided_by ? ` by ${s.decided_by}` : ""}{s.comment ? ` · “${s.comment}”` : ""}</span><small>{formatDateTime(s.decided_at)}</small></li>)}</ul></>}
      {versions.length > 1 && <>
        <h3 className="bn-muted" style={{display: "flex", gap: 6, alignItems: "center"}}><GitCompare aria-hidden="true" style={{width: 16}}/>Compare version
          <select aria-label="First version" value={a.number} onChange={e => setPair([Number(e.target.value), b.number])}>{versions.map(v => <option key={v.number}>{v.number}</option>)}</select> with
          <select aria-label="Second version" value={b.number} onChange={e => setPair([a.number, Number(e.target.value)])}>{versions.map(v => <option key={v.number}>{v.number}</option>)}</select></h3>
        <div className="bn-scroll"><table className="bn-table"><thead><tr><th>Term</th><th>Version {a.number}</th><th>Version {b.number}</th></tr></thead>
          <tbody>{keys.map(k => <tr key={k}><td>{k}</td><td className={ta[k] !== tb[k] ? "bn-diff-del" : undefined}>{ta[k] ?? "—"}</td><td className={ta[k] !== tb[k] ? "bn-diff-add" : undefined}>{tb[k] ?? "—"}</td></tr>)}</tbody></table></div></>}
    </section>
  </BidnetPage>;
}
