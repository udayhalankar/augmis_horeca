"use client";
/* Contract approval: stages, approve / reject / request changes with comments, version history and version compare. Preview. */
import {useState} from "react";
import {GitCompare, History, ListChecks, MessageSquare} from "lucide-react";
import {Button} from "@/components/ui/form";
import {BidnetPage} from "./shell";
import {inr} from "./demo";

type Stage = {name: string; who: string; state: "done" | "current" | "waiting" | "rejected"; when?: string; comment?: string; parallel?: boolean};
const START: Stage[] = [
  {name: "Procurement review", who: "Priya Nair", state: "done", when: "18 Dec, 10:12", comment: "Prices match the winning bid."},
  {name: "Manager approval", who: "Rahul Mehta", state: "done", when: "18 Dec, 16:40", comment: "OK to proceed."},
  {name: "Legal review", who: "Sneha Iyer", state: "done", when: "19 Dec, 11:05", comment: "Warranty clause updated in version 2.", parallel: true},
  {name: "Finance approval", who: "Vikram Shah", state: "current", parallel: true},
];
const VERSIONS = [
  {v: 1, label: "Initial draft", by: "Priya Nair", when: "17 Dec", terms: {Payment: "30 days", Warranty: "Replacement within 15 days", Delivery: "Within 21 days of PO", "Contract value": inr(1068000)}},
  {v: 2, label: "Commercial terms updated", by: "Sneha Iyer", when: "19 Dec", terms: {Payment: "45 days", Warranty: "Replacement within 7 days, on-site service in 48 h", Delivery: "Within 21 days of PO", "Contract value": inr(1068000)}},
];

export function BidnetContractApproval() {
  const [stages, setStages] = useState(START);
  const [comment, setComment] = useState("");
  const [log, setLog] = useState<string[]>([]);
  const current = stages.findIndex(s => s.state === "current");
  function act(kind: "approve" | "reject" | "changes") {
    if (current < 0) return;
    const who = stages[current].who;
    setStages(stages.map((s, i) => i !== current ? s : {...s, state: kind === "approve" ? "done" : "rejected", when: "Now", comment: comment || (kind === "approve" ? "Approved." : "")}));
    setLog([`${who}: ${kind === "approve" ? "approved" : kind === "reject" ? "rejected" : "asked for changes"}${comment ? ` · “${comment}”` : ""}`, ...log]);
    setComment("");
  }
  const needsComment = comment.trim().length < 5;
  const [a, b] = VERSIONS;
  return <BidnetPage title="Contract approval workflow" intro="CT-2026-0007 · PO-2026-0042 · Prime Kitchen Systems · Commercial dishwasher, 2 units · ₹10,68,000. Legal and Finance review in parallel after the Manager.">
    <div className="bn-grid-2">
      <section className="bn-card" aria-labelledby="bn-s"><h2 id="bn-s"><ListChecks aria-hidden="true"/>Approval status</h2>
        <ol className="bn-steps">{stages.map(s => <li key={s.name} className={`bn-step is-${s.state}`}><span><strong>{s.name}</strong>{s.parallel && <small>In parallel</small>}
          <small>{s.who}{s.when ? ` · ${s.when}` : s.state === "current" ? " · waiting for a decision" : ""}</small>{s.comment && <small>“{s.comment}”</small>}</span>
          <span className="bn-muted">{s.state === "done" ? "Approved" : s.state === "current" ? "Now" : s.state === "rejected" ? "Not approved" : "Waiting"}</span></li>)}</ol>
      </section>
      <section className="bn-card" aria-labelledby="bn-a"><h2 id="bn-a"><MessageSquare aria-hidden="true"/>Review actions</h2>
        {current >= 0 ? <><p className="bn-muted">Deciding as {stages[current].who} ({stages[current].name}).</p>
          <textarea aria-label="Reviewer comments" value={comment} onChange={e => setComment(e.target.value)} placeholder="Comments (required to reject or ask for changes)"/>
          <div className="bn-actions"><Button onClick={() => act("approve")}>Approve</Button><Button variant="danger" disabled={needsComment} onClick={() => act("reject")}>Reject with reason</Button>
            <Button variant="secondary" disabled={needsComment} onClick={() => act("changes")}>Request changes</Button></div></>
          : <p className="bn-note" role="status">No decision pending. {stages.some(s => s.state === "rejected") ? "A change request would create version 3 and restart the workflow." : "All approvals are in: the PO can be sent to the supplier."}</p>}
        {log.length > 0 && <ul className="bn-list">{log.map(l => <li key={l}>{l}</li>)}</ul>}
      </section>
    </div>
    <section className="bn-card" aria-labelledby="bn-v"><h2 id="bn-v"><History aria-hidden="true"/>Version history</h2>
      <ul className="bn-list">{VERSIONS.map(v => <li key={v.v}><span><strong>Version {v.v} · {v.label}</strong><small>{v.by} · {v.when}</small></span></li>)}</ul>
      <h3 className="bn-muted" style={{display: "flex", gap: 6, alignItems: "center"}}><GitCompare aria-hidden="true" style={{width: 16}}/>Compare version {a.v} with version {b.v}</h3>
      <div className="bn-scroll"><table className="bn-table"><thead><tr><th>Term</th><th>Version {a.v}</th><th>Version {b.v}</th></tr></thead>
        <tbody>{Object.keys(a.terms).map(k => { const x = a.terms[k as keyof typeof a.terms], y = b.terms[k as keyof typeof b.terms];
          return <tr key={k}><td>{k}</td><td className={x !== y ? "bn-diff-del" : undefined}>{x}</td><td className={x !== y ? "bn-diff-add" : undefined}>{y}</td></tr>; })}</tbody></table></div>
    </section>
  </BidnetPage>;
}
