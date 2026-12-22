"use client";
/* Two suppliers side by side; the better value in each row is highlighted. Preview. */
import {useState, type ReactNode} from "react";
import {Columns2} from "lucide-react";
import {BidnetPage} from "./shell";
import {BIDS, inr, type DemoBid} from "./demo";

type Row = {label: string; a: ReactNode; b: ReactNode; better?: "a" | "b" | null};
const better = (x: number, y: number, lower: boolean): "a" | "b" | null => x === y ? null : (lower ? x < y : x > y) ? "a" : "b";

function rows(a: DemoBid, b: DemoBid): [string, Row[]][] {
  return [
    ["Commercial", [
      {label: "Final total (delivered, excl. GST)", a: inr(a.total), b: inr(b.total), better: better(a.total, b.total, true)},
      ...a.lines.map((l, i) => ({label: `${l.item} · ${l.qty.toLocaleString("en-IN")} ${l.uom}`, a: `₹${a.lines[i].unit.toFixed(2)}`, b: `₹${b.lines[i].unit.toFixed(2)}`, better: better(a.lines[i].unit, b.lines[i].unit, true)})),
      {label: "Freight", a: a.freight, b: b.freight, better: better(a.freightCharge ?? 0, b.freightCharge ?? 0, true)},
      {label: "Payment terms", a: a.payment, b: b.payment, better: better(parseInt(a.payment), parseInt(b.payment), false)},
    ]],
    ["Technical & compliance", [
      {label: "Specification compliance score", a: a.technical, b: b.technical, better: better(a.technical, b.technical, false)},
      {label: "Exceptions / deviations", a: a.deviations, b: b.deviations, better: a.deviations === b.deviations ? null : a.deviations === "None" ? "a" : b.deviations === "None" ? "b" : null},
      {label: "Certifications", a: a.certifications.join(", "), b: b.certifications.join(", "), better: better(a.certifications.length, b.certifications.length, false)},
      {label: "Warranty", a: a.warranty, b: b.warranty},
    ]],
    ["Delivery & risk", [
      {label: "Lead time", a: `${a.leadDays} days`, b: `${b.leadDays} days`, better: better(a.leadDays, b.leadDays, true)},
      {label: "Ships from", a: a.city, b: b.city},
      {label: "Risk notes", a: a.risk, b: b.risk},
      {label: "Delivery score", a: a.delivery, b: b.delivery, better: better(a.delivery, b.delivery, false)},
    ]],
  ];
}

/** a and b come from the address (?a=s1&b=s2), read by the page on the server. */
export function BidnetCompare({first, second}: {first?: string; second?: string}) {
  const [ids, setIds] = useState(() => {
    const ok = (v: string | undefined, d: string) => v && BIDS.some(b => b.id === v) ? v : d;
    const a = ok(first, BIDS[0].id);
    return {a, b: ok(second && second !== a ? second : undefined, BIDS.find(b => b.id !== a)!.id)};
  });
  const a = BIDS.find(x => x.id === ids.a)!, b = BIDS.find(x => x.id === ids.b)!;
  const wins = {a: 0, b: 0};
  const sections = rows(a, b);
  sections.forEach(([, rs]) => rs.forEach(r => { if (r.better) wins[r.better] += 1; }));
  const pick = (side: "a" | "b") => <select aria-label={`Supplier ${side.toUpperCase()}`} value={ids[side]} onChange={e => setIds({...ids, [side]: e.target.value})}>
    {BIDS.map(x => <option key={x.id} value={x.id} disabled={x.id === ids[side === "a" ? "b" : "a"]}>{x.supplier}</option>)}</select>;
  return <BidnetPage title="Compare 2 suppliers" intro="RA-2026-0008 · Room amenities kits. Green marks the better value in each row.">
    <section className="bn-card" aria-labelledby="bn-c"><h2 id="bn-c"><Columns2 aria-hidden="true"/>Side by side</h2>
      <div className="bn-scroll"><table className="bn-table"><thead><tr><th style={{width: "30%"}}>Criterion</th><th>{pick("a")}</th><th>{pick("b")}</th></tr></thead>
        {sections.map(([title, rs]) => <tbody key={title}><tr><th colSpan={3}>{title}</th></tr>
          {rs.map(r => <tr key={r.label}><td>{r.label}</td><td className={r.better === "a" ? "is-better" : undefined}>{r.a}</td><td className={r.better === "b" ? "is-better" : undefined}>{r.b}</td></tr>)}</tbody>)}
        <tfoot><tr><td>Rows where this supplier is better</td><td>{wins.a}</td><td>{wins.b}</td></tr></tfoot></table></div>
      <p className="bn-muted">Difference in total: {inr(Math.abs(a.total - b.total))} ({a.total <= b.total ? a.supplier : b.supplier} is lower).</p>
    </section>
  </BidnetPage>;
}
