"use client";
/* Two suppliers of one auction side by side; the better value in each row is highlighted. */
import Link from "next/link";
import {useState, type ReactNode} from "react";
import {Columns2} from "lucide-react";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {BidnetPage} from "./shell";
import {inr, inr2, num, useLoad} from "./common";
import {rankOffers, type Scorecard} from "./evaluation";

type Row = {label: string; a: ReactNode; b: ReactNode; better?: "a" | "b" | null};
const better = (x: number, y: number, lower: boolean): "a" | "b" | null => x === y || Number.isNaN(x) || Number.isNaN(y) ? null : (lower ? x < y : x > y) ? "a" : "b";
const text = (v: unknown) => (v === undefined || v === null || v === "" ? "—" : String(v));

type Ranked = ReturnType<typeof rankOffers>[number];

function check(r: Ranked, key: string) {
  const c = r.compliance?.checks.find(x => x.key === key);
  if (!c) return "—";
  return <span className={`bn-sla ${c.ok ? "is-ok" : c.required ? "is-overdue" : "is-soon"}`}>{c.ok ? "✓" : "✗"} {c.detail}{!c.ok && !c.required ? " (not required)" : ""}</span>;
}

function documents(auctionId: string, r: Ranked) {
  const docs = r.compliance?.documents ?? [];
  if (!docs.length) return <span className="bn-muted">No documents on file</span>;
  return <ul className="bn-list">{docs.map(d => <li key={`${d.source}-${d.id}`}><a href={`/api/bidnet/auctions/${auctionId}/suppliers/${r.supplier_id}/documents/${d.source}/${d.id}`}>{d.title}</a>
    <small className={d.expired ? "bn-sla is-overdue" : "bn-muted"}>{d.expired ? "Expired" : d.status}{d.expires_on ? ` · valid to ${d.expires_on}` : ""}</small></li>)}</ul>;
}

function complianceRows(auctionId: string, a: Ranked, b: Ranked): Row[] {
  const keys = (a.compliance?.checks ?? b.compliance?.checks ?? []).map(c => [c.key, c.label] as const);
  const okCount = (r: Ranked) => r.compliance?.checks.filter(c => c.required && c.ok).length ?? 0;
  return [
    {label: "Compliance policy", a: a.compliant ? "Meets" : a.excluded ? "Excluded from award" : `Fails · −${a.compliancePenalty} points`,
      b: b.compliant ? "Meets" : b.excluded ? "Excluded from award" : `Fails · −${b.compliancePenalty} points`, better: a.compliant === b.compliant ? better(okCount(a), okCount(b), false) : a.compliant ? "a" : "b"},
    ...keys.map(([k, label]) => {
      const x = a.compliance?.checks.find(c => c.key === k)?.ok, y = b.compliance?.checks.find(c => c.key === k)?.ok;
      return {label, a: check(a, k), b: check(b, k), better: x === y ? null : x ? "a" as const : "b" as const};
    }),
    {label: "Documents on file", a: documents(auctionId, a), b: documents(auctionId, b)},
    {label: "Recorded deviations", a: `${a.deviations?.count ?? 0}${a.deviationPenalty ? ` · −${a.deviationPenalty} points` : ""}`, b: `${b.deviations?.count ?? 0}${b.deviationPenalty ? ` · −${b.deviationPenalty} points` : ""}`,
      better: better(a.deviations?.count ?? 0, b.deviations?.count ?? 0, true)},
  ];
}

function rows(a: Ranked, b: Ranked): [string, Row[]][] {
  const certs = (r: Ranked) => text(r.entry.certifications).split(",").filter(x => x.trim() && x !== "—").length;
  return [
    ["Commercial", [
      {label: "Final total (delivered, excl. GST)", a: inr(a.net_total), b: inr(b.net_total), better: better(num(a.net_total), num(b.net_total), true)},
      ...a.lines.map((l, i) => ({label: `${l.item} · ${num(l.qty).toLocaleString("en-IN")} ${l.uom}`, a: inr2(l.unit), b: b.lines[i] ? inr2(b.lines[i].unit) : "—",
        better: b.lines[i] ? better(num(l.unit), num(b.lines[i].unit), true) : null})),
      {label: "Freight and other charges", a: inr(num(a.commercial?.freight) + num(a.commercial?.other_charges)), b: inr(num(b.commercial?.freight) + num(b.commercial?.other_charges)),
        better: better(num(a.commercial?.freight) + num(a.commercial?.other_charges), num(b.commercial?.freight) + num(b.commercial?.other_charges), true)},
      {label: "Payment terms", a: text(a.entry.payment), b: text(b.entry.payment), better: better(parseInt(String(a.entry.payment)), parseInt(String(b.entry.payment)), false)},
    ]],
    ["Technical & compliance", [
      {label: "Specification compliance score", a: text(a.entry.technical), b: text(b.entry.technical), better: better(num(a.entry.technical), num(b.entry.technical), false)},
      {label: "Exceptions / deviations", a: text(a.entry.deviations), b: text(b.entry.deviations)},
      {label: "Certifications", a: text(a.entry.certifications), b: text(b.entry.certifications), better: better(certs(a), certs(b), false)},
      {label: "Warranty", a: text(a.entry.warranty), b: text(b.entry.warranty)},
    ]],
    ["Delivery & risk", [
      {label: "Lead time", a: a.entry.lead_days ? `${a.entry.lead_days} days` : "—", b: b.entry.lead_days ? `${b.entry.lead_days} days` : "—",
        better: a.entry.lead_days && b.entry.lead_days ? better(num(a.entry.lead_days), num(b.entry.lead_days), true) : null},
      {label: "Ships from", a: text(a.city), b: text(b.city)},
      {label: "Risk notes", a: text(a.entry.risk), b: text(b.entry.risk)},
      {label: "Delivery score", a: text(a.entry.delivery), b: text(b.entry.delivery), better: better(num(a.entry.delivery), num(b.entry.delivery), false)},
      {label: "Weighted score", a: a.score.toFixed(1), b: b.score.toFixed(1), better: better(a.score, b.score, false)},
    ]],
  ];
}

/** auction, a and b (supplier ids) come from the address, read by the page on the server. */
export function BidnetCompare({auctionId, first, second}: {auctionId?: string; first?: string; second?: string}) {
  const {data, error} = useLoad<Scorecard>(auctionId ? `/bidnet/auctions/${auctionId}/scorecard` : null);
  const [ids, setIds] = useState<{a?: string; b?: string}>({a: first, b: second});
  if (!auctionId) return <BidnetPage title="Compare 2 suppliers" intro="Open an auction on Supplier comparison and tick two suppliers."><p><Link href="/bidnet/evaluation">Go to Supplier comparison →</Link></p></BidnetPage>;
  if (!data) return <BidnetPage title="Compare 2 suppliers" intro="Loading…"><ErrorMessage error={error}/></BidnetPage>;
  const ranked = rankOffers(data.offers, data.scorecard.weights, data.scorecard.scores, data.compliance_policy, data.deviation_points ?? 0);
  if (ranked.length < 2) return <BidnetPage title="Compare 2 suppliers" intro={`${data.auction.code} · ${data.auction.title}`}><p className="bn-muted">At least two eligible bids are needed to compare.</p></BidnetPage>;
  const find = (id?: string, not?: string) => ranked.find(r => r.supplier_id === id && r.supplier_id !== not);
  const a = find(ids.a) ?? ranked[0];
  const b = find(ids.b, a.supplier_id) ?? ranked.find(r => r.supplier_id !== a.supplier_id)!;
  const wins = {a: 0, b: 0};
  const sections: [string, Row[]][] = [...rows(a, b), ["Compliance checklist", complianceRows(auctionId, a, b)]];
  sections.forEach(([, rs]) => rs.forEach(r => { if (r.better) wins[r.better] += 1; }));
  const pick = (side: "a" | "b") => <select aria-label={`Supplier ${side.toUpperCase()}`} value={side === "a" ? a.supplier_id : b.supplier_id} onChange={e => setIds({a: a.supplier_id, b: b.supplier_id, [side]: e.target.value})}>
    {ranked.map(x => <option key={x.supplier_id} value={x.supplier_id} disabled={x.supplier_id === (side === "a" ? b : a).supplier_id}>{x.supplier}</option>)}</select>;
  return <BidnetPage title="Compare 2 suppliers" intro={`${data.auction.code} · ${data.auction.title}. Green marks the better value in each row. Scores and notes come from the saved evaluation.`}>
    <section className="bn-card" aria-labelledby="bn-c"><h2 id="bn-c"><Columns2 aria-hidden="true"/>Side by side</h2>
      <div className="bn-scroll"><table className="bn-table"><thead><tr><th style={{width: "30%"}}>Criterion</th><th>{pick("a")}</th><th>{pick("b")}</th></tr></thead>
        {sections.map(([title, rs]) => <tbody key={title}><tr><th colSpan={3}>{title}</th></tr>
          {rs.map(r => <tr key={r.label}><td>{r.label}</td><td className={r.better === "a" ? "is-better" : undefined}>{r.a}</td><td className={r.better === "b" ? "is-better" : undefined}>{r.b}</td></tr>)}</tbody>)}
        <tfoot><tr><td>Rows where this supplier is better</td><td>{wins.a}</td><td>{wins.b}</td></tr></tfoot></table></div>
      <p className="bn-muted">Difference in total: {inr(Math.abs(num(a.net_total) - num(b.net_total)))} ({num(a.net_total) <= num(b.net_total) ? a.supplier : b.supplier} is lower).</p>
      <Link href={`/bidnet/evaluation?auction=${auctionId}`}>← Back to the evaluation</Link>
    </section>
  </BidnetPage>;
}
