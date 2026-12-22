"use client";
/* Supplier comparison: final bids scored on price, technical, commercial and delivery with weights the buyer sets. Preview. */
import Link from "next/link";
import {useMemo, useState} from "react";
import {Award, Scale, SlidersHorizontal} from "lucide-react";
import {Button} from "@/components/ui/form";
import {BidnetPage} from "./shell";
import {BIDS, START_PRICE_0008, inr, pct} from "./demo";

const CRITERIA = [["price", "Price"], ["technical", "Technical compliance"], ["commercial", "Commercial terms"], ["delivery", "Delivery"]] as const;
type Key = typeof CRITERIA[number][0];

export function BidnetEvaluation() {
  const [weights, setWeights] = useState<Record<Key, number>>({price: 50, technical: 25, commercial: 15, delivery: 10});
  const [picked, setPicked] = useState<string[]>([BIDS[0].id, BIDS[1].id]);
  const [award, setAward] = useState(BIDS[0].id);
  const [comment, setComment] = useState("");
  const [note, setNote] = useState("");
  const sum = Object.values(weights).reduce((a, b) => a + b, 0);
  const lowest = Math.min(...BIDS.map(b => b.total));
  const ranked = useMemo(() => BIDS.map(b => {
    const parts = {price: lowest / b.total * 100, technical: b.technical, commercial: b.commercial, delivery: b.delivery};
    const score = sum ? CRITERIA.reduce((s, [k]) => s + parts[k] * weights[k], 0) / sum : 0;
    return {...b, parts, score};
  }).sort((a, b) => b.score - a.score), [weights, sum, lowest]);
  const best = ranked[0];
  const chosen = ranked.find(r => r.id === award)!;
  const toggle = (id: string) => setPicked(p => p.includes(id) ? p.filter(x => x !== id) : [...p.slice(-1), id]);

  return <BidnetPage title="Supplier comparison" intro="RA-2026-0008 · Room amenities kits for 120 rooms. Final bids from the 4 qualified suppliers, scored with the weights below.">
    <section className="bn-card" aria-labelledby="bn-w"><h2 id="bn-w"><SlidersHorizontal aria-hidden="true"/>Evaluation weights</h2>
      <div className="bn-weights">{CRITERIA.map(([k, l]) => <label key={k}>{l} · {weights[k]}%
        <input type="range" min={0} max={100} step={5} value={weights[k]} onChange={e => setWeights({...weights, [k]: Number(e.target.value)})}/></label>)}</div>
      <p className={sum === 100 ? "bn-muted" : "bn-sla is-soon"}>Weights add up to {sum}%{sum === 100 ? "." : ". Scores are scaled to 100, but most policies require exactly 100%."} Price score: lowest total ÷ supplier total × 100.</p>
    </section>
    <section className="bn-card" aria-labelledby="bn-r"><h2 id="bn-r"><Scale aria-hidden="true"/>Supplier results</h2>
      <div className="bn-scroll"><table className="bn-table"><thead><tr><th>Compare</th><th>Rank</th><th>Supplier</th><th className="num">Final total</th><th className="num">Saving vs start</th>
        {CRITERIA.map(([k, l]) => <th key={k} className="num">{l}</th>)}<th className="num">Lead time</th><th>Weighted score</th></tr></thead>
        <tbody>{ranked.map((r, i) => <tr key={r.id} className={i === 0 ? "is-best" : undefined}>
          <td><input type="checkbox" aria-label={`Compare ${r.supplier}`} checked={picked.includes(r.id)} onChange={() => toggle(r.id)}/></td>
          <td>{i + 1}</td><td><strong>{r.supplier}</strong><br/><small className="bn-muted">{r.city} · {r.deviations === "None" ? "No deviations" : "Has deviations"}</small></td>
          <td className="num">{inr(r.total)}</td><td className="num">{pct((START_PRICE_0008 - r.total) / START_PRICE_0008 * 100)}</td>
          {CRITERIA.map(([k]) => <td key={k} className="num">{r.parts[k].toFixed(0)}</td>)}<td className="num">{r.leadDays} days</td>
          <td><strong>{r.score.toFixed(1)}</strong><div className="bn-bar" aria-hidden="true"><span style={{width: `${r.score}%`}}/></div></td></tr>)}</tbody></table></div>
      <div className="bn-actions"><Link className={`button-secondary${picked.length === 2 ? "" : " is-disabled"}`} aria-disabled={picked.length !== 2}
        href={picked.length === 2 ? `/bidnet/compare?a=${picked[0]}&b=${picked[1]}` : "#"}>Compare the 2 selected suppliers</Link>
        <span className="bn-muted">{picked.length === 2 ? "" : "Tick two suppliers to compare them side by side."}</span></div>
    </section>
    <section className="bn-card" aria-labelledby="bn-d"><h2 id="bn-d"><Award aria-hidden="true"/>Decision</h2>
      <div className="bn-form"><label>Recommend award to<select value={award} onChange={e => setAward(e.target.value)}>{ranked.map(r => <option key={r.id} value={r.id}>{r.supplier} · {r.score.toFixed(1)}</option>)}</select></label>
        <label className="is-wide">Evaluation comments {award !== best.id && <small className="bn-sla is-soon">Required: you are not recommending the top-scored supplier</small>}
          <textarea value={comment} onChange={e => setComment(e.target.value)} placeholder="Why this supplier: price, compliance, delivery, risk…"/></label></div>
      <p className="bn-muted">Award value {inr(chosen.total)} · saving {inr(START_PRICE_0008 - chosen.total)} against the starting price. Approval goes to the chain for awards above ₹5 lakh (see Approval chain builder).</p>
      <div className="bn-actions"><Button disabled={award !== best.id && comment.trim().length < 10} onClick={() => setNote(`Preview: award to ${chosen.supplier} (${inr(chosen.total)}) would be sent for approval.`)}>Submit for approval</Button>
        <Button variant="secondary" onClick={() => setNote("Preview: evaluation comments would be saved as a draft.")}>Save draft</Button></div>
      {note && <p className="bn-note" role="status">{note}</p>}
    </section>
  </BidnetPage>;
}
