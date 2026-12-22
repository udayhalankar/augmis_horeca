"use client";
/* Supplier comparison: final bids scored on price, technical, commercial and delivery with weights the buyer sets,
   then the recommended award goes to the common approval inbox. */
import Link from "next/link";
import {useMemo, useState} from "react";
import {Award, ClipboardList, Scale, SlidersHorizontal} from "lucide-react";
import {Button} from "@/components/ui/form";
import {StatusBadge} from "@/components/ui/display";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {api} from "@/lib/api";
import {BidnetPage} from "./shell";
import {AUCTION_STATUS, inr, newCommand, num, pct, useLoad, type Overview} from "./common";

const CRITERIA = [["price", "Price"], ["technical", "Technical compliance"], ["commercial", "Commercial terms"], ["delivery", "Delivery"]] as const;
type Key = typeof CRITERIA[number][0];
type Entry = {technical?: number | string; commercial?: number | string; delivery?: number | string; lead_days?: number | string; payment?: string; freight?: string;
  warranty?: string; certifications?: string; deviations?: string; risk?: string};
export type Offer = {bid_id: string; supplier_id: string; supplier: string; city: string; net_total: string; rank: number | null; eligible: boolean;
  commercial: {freight?: string; other_charges?: string; gross_total?: string} | null; lines: {item: string; qty: string; uom: string; unit: string}[]};
export type Scorecard = {auction: {id: string; code: string; title: string; status: string; version: number; revision: number; starting_price: string};
  offers: Offer[]; awards: {id: string; status: string; supplier_id: string; purchase_order_code: string | null; justification: string}[]; issue: string; can_recommend: boolean;
  scorecard: {weights: Record<Key, number>; scores: Record<string, Entry>; selected_bid_id: string | null; comment: string; award_id: string | null; updated_by: string | null; version: number}};

/** Price score is lowest total ÷ supplier total × 100; the other scores are entered by the evaluators. */
export function rankOffers(offers: Offer[], weights: Record<Key, number>, scores: Record<string, Entry>) {
  const eligible = offers.filter(o => o.eligible);
  const lowest = Math.min(...eligible.map(o => num(o.net_total)));
  const sum = Object.values(weights).reduce((a, b) => a + b, 0);
  return eligible.map(o => {
    const e = scores[o.supplier_id] ?? {};
    const parts = {price: lowest / num(o.net_total) * 100, technical: num(e.technical), commercial: num(e.commercial), delivery: num(e.delivery)};
    const score = sum ? CRITERIA.reduce((s, [k]) => s + parts[k] * weights[k], 0) / sum : 0;
    return {...o, parts, score, entry: e};
  }).sort((a, b) => b.score - a.score || num(a.net_total) - num(b.net_total));
}

function Picker() {
  const {data, error} = useLoad<Overview>("/bidnet/overview");
  const ready = (data?.auctions ?? []).filter(a => ["closed", "evaluation", "awarded"].includes(a.status));
  return <BidnetPage title="Supplier comparison" intro="Choose a closed auction to score its final bids.">
    <ErrorMessage error={error}/>
    <section className="bn-card"><h2><ClipboardList aria-hidden="true"/>Closed auctions</h2>
      {data && !ready.length && <p className="bn-muted">No closed auctions yet. Auctions appear here once bidding has closed.</p>}
      <ul className="bn-list">{ready.map(a => <li key={a.id}><span><strong>{a.title}</strong><small>{a.code} · {a.bids} bids · best {inr(a.best)}</small></span>
        <span className="bn-actions"><StatusBadge status={a.status}>{AUCTION_STATUS[a.status]}</StatusBadge><Link href={`/bidnet/evaluation?auction=${a.id}`}>Evaluate</Link></span></li>)}</ul>
    </section>
  </BidnetPage>;
}

export function BidnetEvaluation({auctionId}: {auctionId?: string}) {
  if (!auctionId) return <Picker/>;
  return <Evaluation auctionId={auctionId}/>;
}

function Evaluation({auctionId}: {auctionId: string}) {
  const path = `/bidnet/auctions/${auctionId}/scorecard`;
  const {data, setData, error, setError} = useLoad<Scorecard>(path);
  const [note, setNote] = useState("");
  if (!data) return <BidnetPage title="Supplier comparison" intro="Loading…"><ErrorMessage error={error}/></BidnetPage>;
  // The form starts again from the saved evaluation each time the server returns a new version.
  return <EvaluationForm key={`${data.scorecard.version}-${data.scorecard.award_id}`} data={data} path={path} auctionId={auctionId} error={error} note={note}
    onSaved={(d, n) => { setData(d); setNote(n); }} onError={e => { setError(e); setNote(""); }}/>;
}

function EvaluationForm({data, path, auctionId, error, note, onSaved, onError}: {data: Scorecard; path: string; auctionId: string; error: unknown; note: string;
  onSaved: (d: Scorecard, note: string) => void; onError: (e: unknown) => void}) {
  const [weights, setWeights] = useState<Record<Key, number>>(data.scorecard.weights);
  const [scores, setScores] = useState<Record<string, Entry>>(data.scorecard.scores);
  const initial = rankOffers(data.offers, data.scorecard.weights, data.scorecard.scores);
  const [picked, setPicked] = useState<string[]>(initial.slice(0, 2).map(r => r.supplier_id));
  const [award, setAward] = useState(data.scorecard.selected_bid_id ?? initial[0]?.bid_id ?? "");
  const [comment, setComment] = useState(data.scorecard.comment);
  const [busy, setBusy] = useState(false);
  const ranked = useMemo(() => rankOffers(data.offers, weights, scores), [data, weights, scores]);
  const sum = Object.values(weights).reduce((a, b) => a + b, 0);
  const start = num(data.auction.starting_price);
  const best = ranked[0];
  const chosen = ranked.find(r => r.bid_id === award);
  const sent = !!data.scorecard.award_id;
  const locked = sent || !!data.issue;
  const setScore = (supplier: string, key: keyof Entry, value: string) => setScores({...scores, [supplier]: {...scores[supplier], [key]: value}});
  const toggle = (id: string) => setPicked(p => p.includes(id) ? p.filter(x => x !== id) : [...p.slice(-1), id]);
  const body = () => ({version: data.scorecard.version, weights, scores, selected_bid_id: award || null, comment});
  async function save(submit: boolean) {
    setBusy(true);
    try {
      const result = await api.request<Scorecard>(submit ? `${path}/submit` : path, submit ? "POST" : "PUT", submit ? {...body(), command_id: newCommand()} : body());
      onSaved(result, submit ? `Award to ${chosen?.supplier} sent for approval. It appears in Approvals for an independent approver.` : "Evaluation saved.");
    } catch (e) { onError(e); setBusy(false); }
  }
  const awardRow = data.awards.find(a => a.id === data.scorecard.award_id) ?? data.awards.find(a => a.status !== "rejected");

  return <BidnetPage title="Supplier comparison" intro={`${data.auction.code} · ${data.auction.title}. Final bids from ${ranked.length} eligible suppliers, scored with the weights below.`}>
    <ErrorMessage error={error}/>
    {data.issue && <p className="bn-sla is-soon" role="note">{data.issue}</p>}
    <section className="bn-card" aria-labelledby="bn-w"><h2 id="bn-w"><SlidersHorizontal aria-hidden="true"/>Evaluation weights</h2>
      <div className="bn-weights">{CRITERIA.map(([k, l]) => <label key={k}>{l} · {weights[k]}%
        <input type="range" min={0} max={100} step={5} disabled={locked} value={weights[k]} onChange={e => setWeights({...weights, [k]: Number(e.target.value)})}/></label>)}</div>
      <p className={sum === 100 ? "bn-muted" : "bn-sla is-soon"}>Weights add up to {sum}%{sum === 100 ? "." : ". They must add up to exactly 100% before the award is sent for approval."} Price score: lowest total ÷ supplier total × 100.</p>
    </section>
    <section className="bn-card" aria-labelledby="bn-r"><h2 id="bn-r"><Scale aria-hidden="true"/>Supplier results</h2>
      <div className="bn-scroll"><table className="bn-table"><thead><tr><th>Compare</th><th>Rank</th><th>Supplier</th><th className="num">Final total</th><th className="num">Saving vs start</th>
        {CRITERIA.map(([k, l]) => <th key={k} className="num">{l}</th>)}<th>Weighted score</th></tr></thead>
        <tbody>{ranked.map((r, i) => <tr key={r.bid_id} className={i === 0 ? "is-best" : undefined}>
          <td><input type="checkbox" aria-label={`Compare ${r.supplier}`} checked={picked.includes(r.supplier_id)} onChange={() => toggle(r.supplier_id)}/></td>
          <td>{i + 1}</td><td><strong>{r.supplier}</strong>{r.city && <><br/><small className="bn-muted">{r.city}</small></>}</td>
          <td className="num">{inr(r.net_total)}</td><td className="num">{start ? pct((start - num(r.net_total)) / start * 100) : "—"}</td>
          <td className="num">{r.parts.price.toFixed(0)}</td>
          {(["technical", "commercial", "delivery"] as const).map(k => <td key={k} className="num"><input type="number" min={0} max={100} disabled={locked} aria-label={`${k} score of ${r.supplier}`}
            value={scores[r.supplier_id]?.[k] ?? ""} onChange={e => setScore(r.supplier_id, k, e.target.value)} style={{width: 70}}/></td>)}
          <td><strong>{r.score.toFixed(1)}</strong><div className="bn-bar" aria-hidden="true"><span style={{width: `${Math.min(100, r.score)}%`}}/></div></td></tr>)}</tbody></table></div>
      <div className="bn-actions"><Link className={`button-secondary${picked.length === 2 ? "" : " is-disabled"}`} aria-disabled={picked.length !== 2}
        href={picked.length === 2 ? `/bidnet/compare?auction=${auctionId}&a=${picked[0]}&b=${picked[1]}` : "#"}>Compare the 2 selected suppliers</Link>
        <span className="bn-muted">{picked.length === 2 ? "Save first so the comparison shows your latest scores." : "Tick two suppliers to compare them side by side."}</span></div>
    </section>
    <section className="bn-card" aria-labelledby="bn-x"><h2 id="bn-x"><ClipboardList aria-hidden="true"/>Evaluation details</h2>
      <p className="bn-muted">What the evaluators found for each supplier. It is shown in the side-by-side comparison and kept with the evaluation.</p>
      <div className="bn-scroll"><table className="bn-table"><thead><tr><th>Supplier</th><th>Lead time (days)</th><th>Payment terms</th><th>Warranty</th><th>Certifications</th><th>Deviations</th><th>Risk</th></tr></thead>
        <tbody>{ranked.map(r => <tr key={r.bid_id}><td><strong>{r.supplier}</strong></td>
          {(["lead_days", "payment", "warranty", "certifications", "deviations", "risk"] as const).map(k => <td key={k}><input disabled={locked} aria-label={`${k} of ${r.supplier}`} type={k === "lead_days" ? "number" : "text"}
            value={scores[r.supplier_id]?.[k] ?? ""} onChange={e => setScore(r.supplier_id, k, e.target.value)}/></td>)}</tr>)}</tbody></table></div>
    </section>
    <section className="bn-card" aria-labelledby="bn-d"><h2 id="bn-d"><Award aria-hidden="true"/>Decision</h2>
      {sent && awardRow ? <p className="bn-note" role="status">Award sent for approval{data.scorecard.updated_by ? ` by ${data.scorecard.updated_by}` : ""}: <StatusBadge status={awardRow.status}/>
        {awardRow.status === "approved" && <> · PO {awardRow.purchase_order_code} created. <Link href="/bidnet/contracts">Draft the contract →</Link></>}</p> : <>
        <div className="bn-form"><label>Recommend award to<select value={award} disabled={locked} onChange={e => setAward(e.target.value)}>{ranked.map(r => <option key={r.bid_id} value={r.bid_id}>{r.supplier} · {r.score.toFixed(1)}</option>)}</select></label>
          <label className="is-wide">Evaluation comments {best && award !== best.bid_id && <small className="bn-sla is-soon">Required: you are not recommending the top-scored supplier</small>}
            <textarea value={comment} disabled={locked} onChange={e => setComment(e.target.value)} placeholder="Why this supplier: price, compliance, delivery, risk…"/></label></div>
        {chosen && <p className="bn-muted">Award value {inr(chosen.net_total)}{start ? ` · saving ${inr(start - num(chosen.net_total))} against the starting price` : ""}. An independent approver reviews it in Approvals; approval creates the PO.</p>}
        <div className="bn-actions"><Button disabled={busy || locked || !data.can_recommend || sum !== 100 || (!!best && award !== best.bid_id && comment.trim().length < 10)} onClick={() => save(true)}>Submit for approval</Button>
          <Button variant="secondary" disabled={busy || locked} onClick={() => save(false)}>Save draft</Button></div>
        {!data.can_recommend && !data.issue && <p className="bn-muted">You can score, but recommending an award needs the award permission.</p>}</>}
      {note && <p className="bn-note" role="status">{note}</p>}
    </section>
  </BidnetPage>;
}
