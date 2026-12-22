"use client";
/* Supplier comparison: final bids scored on price, technical, commercial and delivery with weights the buyer sets,
   then the recommended award goes to the common approval inbox. */
import Link from "next/link";
import {useMemo, useState} from "react";
import {AlertTriangle, Award, ClipboardList, Scale, ShieldCheck, SlidersHorizontal} from "lucide-react";
import {Button} from "@/components/ui/form";
import {StatusBadge} from "@/components/ui/display";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {api} from "@/lib/api";
import {formatDateTime} from "@/lib/format";
import {BidnetPage} from "./shell";
import {AUCTION_STATUS, DEVIATION_KIND, inr, newCommand, num, pct, useLoad, type Overview} from "./common";

const CRITERIA = [["price", "Price"], ["technical", "Technical compliance"], ["commercial", "Commercial terms"], ["delivery", "Delivery"]] as const;
type Key = typeof CRITERIA[number][0];
type Entry = {technical?: number | string; commercial?: number | string; delivery?: number | string; lead_days?: number | string; payment?: string; freight?: string;
  warranty?: string; certifications?: string; deviations?: string; risk?: string};
export type Compliance = {passed: boolean; failed: string[]; checks: {key: string; label: string; required: boolean; ok: boolean; detail: string}[];
  documents: {source: "onboarding" | "certificate"; id: string; title: string; filename: string; status: string; expires_on: string | null; expired: boolean}[]};
export type Policy = {checks: string[]; mode: "penalty" | "exclude"; penalty: number; labels: Record<string, string>; frozen?: boolean; version?: number; can_manage?: boolean;
  relaxed?: boolean; can_restore?: boolean; contract?: {quantity_tolerance: number; extras_cap: number}};
type PendingDoc = {id: string; supplier: string; label: string; title: string; filename: string; expires_on: string | null; uploaded_at: string; version: number};
export type DeviationRow = {id: string; kind: string; label: string; note: string; at: string; status: "active" | "withdrawn"; withdrawn_reason: string; auction_code: string | null; contract_code: string | null; recorded_by: string; version: number};
export type Deviations = {count: number; months: number; items: DeviationRow[]};
export type Offer = {bid_id: string; supplier_id: string; supplier: string; city: string; net_total: string; rank: number | null; eligible: boolean; compliance?: Compliance | null; deviations?: Deviations;
  commercial: {freight?: string; other_charges?: string; gross_total?: string} | null; lines: {item: string; qty: string; uom: string; unit: string}[]};
export type Scorecard = {auction: {id: string; code: string; title: string; status: string; version: number; revision: number; starting_price: string};
  offers: Offer[]; compliance_policy: Policy; deviation_points?: number; awards: {id: string; status: string; supplier_id: string; purchase_order_code: string | null; justification: string}[]; issue: string; can_recommend: boolean;
  scorecard: {weights: Record<Key, number>; scores: Record<string, Entry>; selected_bid_id: string | null; comment: string; award_id: string | null; updated_by: string | null; version: number}};

/** Price score is lowest total ÷ supplier total × 100; the other scores are entered by the evaluators. A supplier
    failing a required compliance check loses the policy's penalty points, or is excluded from award. Each recorded
    deviation costs the auction's deviation points (0 unless the company turned it on). Same rule as the server. */
export function rankOffers(offers: Offer[], weights: Record<Key, number>, scores: Record<string, Entry>, policy?: Policy, deviationPoints = 0) {
  const eligible = offers.filter(o => o.eligible);
  const lowest = Math.min(...eligible.map(o => num(o.net_total)));
  const sum = Object.values(weights).reduce((a, b) => a + b, 0);
  return eligible.map(o => {
    const e = scores[o.supplier_id] ?? {};
    const parts = {price: lowest / num(o.net_total) * 100, technical: num(e.technical), commercial: num(e.commercial), delivery: num(e.delivery)};
    const base = sum ? CRITERIA.reduce((s, [k]) => s + parts[k] * weights[k], 0) / sum : 0;
    const compliant = o.compliance?.passed ?? true;
    const compliancePenalty = compliant || policy?.mode !== "penalty" ? 0 : policy.penalty;
    const deviationPenalty = deviationPoints * (o.deviations?.count ?? 0);
    const penalty = compliancePenalty + deviationPenalty;
    const excluded = !compliant && policy?.mode === "exclude";
    return {...o, parts, base, penalty, compliancePenalty, deviationPenalty, compliant, excluded, score: Math.max(0, base - penalty), entry: e};
  }).sort((a, b) => Number(a.excluded) - Number(b.excluded) || b.score - a.score || num(a.net_total) - num(b.net_total));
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
  const {data, setData, error, setError, reload} = useLoad<Scorecard>(path);
  const [note, setNote] = useState("");
  if (!data) return <BidnetPage title="Supplier comparison" intro="Loading…"><ErrorMessage error={error}/></BidnetPage>;
  // The form starts again from the saved evaluation each time the server returns a new version.
  return <EvaluationForm key={`${data.scorecard.version}-${data.scorecard.award_id}`} data={data} path={path} auctionId={auctionId} error={error} note={note}
    onSaved={(d, n) => { setData(d); setNote(n); }} onError={e => { setError(e); setNote(""); }} onPolicy={reload}/>;
}

function EvaluationForm({data, path, auctionId, error, note, onSaved, onError, onPolicy}: {data: Scorecard; path: string; auctionId: string; error: unknown; note: string;
  onSaved: (d: Scorecard, note: string) => void; onError: (e: unknown) => void; onPolicy: () => void}) {
  const [weights, setWeights] = useState<Record<Key, number>>(data.scorecard.weights);
  const [scores, setScores] = useState<Record<string, Entry>>(data.scorecard.scores);
  const points = data.deviation_points ?? 0;
  const initial = rankOffers(data.offers, data.scorecard.weights, data.scorecard.scores, data.compliance_policy, points);
  const [picked, setPicked] = useState<string[]>(initial.slice(0, 2).map(r => r.supplier_id));
  const [award, setAward] = useState(data.scorecard.selected_bid_id ?? initial[0]?.bid_id ?? "");
  const [comment, setComment] = useState(data.scorecard.comment);
  const [busy, setBusy] = useState(false);
  const ranked = useMemo(() => rankOffers(data.offers, weights, scores, data.compliance_policy, points), [data, weights, scores, points]);
  const sum = Object.values(weights).reduce((a, b) => a + b, 0);
  const start = num(data.auction.starting_price);
  const best = ranked[0];
  const chosen = ranked.find(r => r.bid_id === award);
  const sent = !!data.scorecard.award_id;
  const needReason = !!chosen && ((!!best && award !== best.bid_id) || !chosen.compliant);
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
    <PolicyCard policy={data.compliance_policy} onSaved={onPolicy}/>
    <section className="bn-card" aria-labelledby="bn-r"><h2 id="bn-r"><Scale aria-hidden="true"/>Supplier results</h2>
      <div className="bn-scroll"><table className="bn-table"><thead><tr><th>Compare</th><th>Rank</th><th>Supplier</th><th>Compliance</th><th className="num">Deviations</th><th className="num">Final total</th><th className="num">Saving vs start</th>
        {CRITERIA.map(([k, l]) => <th key={k} className="num">{l}</th>)}<th>Weighted score</th></tr></thead>
        <tbody>{ranked.map((r, i) => <tr key={r.bid_id} className={i === 0 ? "is-best" : undefined}>
          <td><input type="checkbox" aria-label={`Compare ${r.supplier}`} checked={picked.includes(r.supplier_id)} onChange={() => toggle(r.supplier_id)}/></td>
          <td>{i + 1}</td><td><strong>{r.supplier}</strong>{r.city && <><br/><small className="bn-muted">{r.city}</small></>}</td>
          <td>{r.compliant ? <span className="bn-sla is-ok">Meets policy</span>
            : <span className={`bn-sla ${r.excluded ? "is-overdue" : "is-soon"}`} title={r.compliance?.failed.join(", ")}>{r.excluded ? "Excluded" : `−${r.compliancePenalty} pts`} · {r.compliance?.failed.length} missing</span>}</td>
          <td className="num">{r.deviations?.count ? <a href={`#bn-dev-${r.supplier_id}`} className={`bn-sla ${r.deviationPenalty ? "is-soon" : ""}`} title={r.deviations.items.map(d => d.label).join(", ")}>{r.deviations.count}{r.deviationPenalty ? ` · −${r.deviationPenalty} pts` : ""}</a> : "None"}</td>
          <td className="num">{inr(r.net_total)}</td><td className="num">{start ? pct((start - num(r.net_total)) / start * 100) : "—"}</td>
          <td className="num">{r.parts.price.toFixed(0)}</td>
          {(["technical", "commercial", "delivery"] as const).map(k => <td key={k} className="num"><input type="number" min={0} max={100} disabled={locked} aria-label={`${k} score of ${r.supplier}`}
            value={scores[r.supplier_id]?.[k] ?? ""} onChange={e => setScore(r.supplier_id, k, e.target.value)} style={{width: 70}}/></td>)}
          <td><strong>{r.score.toFixed(1)}</strong>{r.penalty > 0 && <small className="bn-muted"> ({r.base.toFixed(1)}{r.compliancePenalty ? ` − ${r.compliancePenalty} compliance` : ""}{r.deviationPenalty ? ` − ${r.deviationPenalty} deviations` : ""})</small>}<div className="bn-bar" aria-hidden="true"><span style={{width: `${Math.min(100, r.score)}%`}}/></div></td></tr>)}</tbody></table></div>
      <div className="bn-actions"><Link className={`button-secondary${picked.length === 2 ? "" : " is-disabled"}`} aria-disabled={picked.length !== 2}
        href={picked.length === 2 ? `/bidnet/compare?auction=${auctionId}&a=${picked[0]}&b=${picked[1]}` : "#"}>Compare the 2 selected suppliers</Link>
        <span className="bn-muted">{picked.length === 2 ? "Save first so the comparison shows your latest scores." : "Tick two suppliers to compare them side by side."}</span></div>
    </section>
    <DeviationsCard offers={ranked} points={points} canAdd={data.can_recommend} onChanged={onPolicy}/>
    <section className="bn-card" aria-labelledby="bn-x"><h2 id="bn-x"><ClipboardList aria-hidden="true"/>Evaluation details</h2>
      <p className="bn-muted">What the evaluators found for each supplier. It is shown in the side-by-side comparison and kept with the evaluation.</p>
      <div className="bn-scroll"><table className="bn-table"><thead><tr><th>Supplier</th><th>Lead time (days)</th><th>Payment terms</th><th>Warranty</th><th>Certifications</th><th>Deviations from the specification</th><th>Risk</th></tr></thead>
        <tbody>{ranked.map(r => <tr key={r.bid_id}><td><strong>{r.supplier}</strong></td>
          {(["lead_days", "payment", "warranty", "certifications", "deviations", "risk"] as const).map(k => <td key={k}><input disabled={locked} aria-label={`${k} of ${r.supplier}`} type={k === "lead_days" ? "number" : "text"}
            value={scores[r.supplier_id]?.[k] ?? ""} onChange={e => setScore(r.supplier_id, k, e.target.value)}/></td>)}</tr>)}</tbody></table></div>
    </section>
    <section className="bn-card" aria-labelledby="bn-d"><h2 id="bn-d"><Award aria-hidden="true"/>Decision</h2>
      {sent && awardRow ? <p className="bn-note" role="status">Award sent for approval{data.scorecard.updated_by ? ` by ${data.scorecard.updated_by}` : ""}: <StatusBadge status={awardRow.status}/>
        {awardRow.status === "approved" && <> · PO {awardRow.purchase_order_code} created. <Link href="/bidnet/contracts">Draft the contract →</Link></>}</p> : <>
        <div className="bn-form"><label>Recommend award to<select value={award} disabled={locked} onChange={e => setAward(e.target.value)}>{ranked.map(r => <option key={r.bid_id} value={r.bid_id} disabled={r.excluded}>{r.supplier} · {r.score.toFixed(1)}{r.excluded ? " · excluded" : ""}</option>)}</select></label>
          <label className="is-wide">Evaluation comments {needReason && <small className="bn-sla is-soon">Required: {chosen && !chosen.compliant ? "this supplier does not meet the compliance policy" : "you are not recommending the top-scored supplier"}</small>}
            <textarea value={comment} disabled={locked} onChange={e => setComment(e.target.value)} placeholder="Why this supplier: price, compliance, delivery, risk…"/></label></div>
        {chosen && !chosen.compliant && <p className="bn-sla is-soon" role="note">Missing: {chosen.compliance?.failed.join(", ")}.{chosen.excluded ? " The company policy excludes this supplier from award." : " The reason and the missing items go to the approver."}</p>}
        {chosen && <p className="bn-muted">Award value {inr(chosen.net_total)}{start ? ` · saving ${inr(start - num(chosen.net_total))} against the starting price` : ""}. An independent approver reviews it in Approvals; approval creates the PO.</p>}
        <div className="bn-actions"><Button disabled={busy || locked || !data.can_recommend || sum !== 100 || !!chosen?.excluded || (needReason && comment.trim().length < 10)} onClick={() => save(true)}>Submit for approval</Button>
          <Button variant="secondary" disabled={busy || locked} onClick={() => save(false)}>Save draft</Button></div>
        {!data.can_recommend && !data.issue && <p className="bn-muted">You can score, but recommending an award needs the award permission.</p>}</>}
      {note && <p className="bn-note" role="status">{note}</p>}
    </section>
  </BidnetPage>;
}

/** The company's compliance policy: which checks are required and what failing one costs. Frozen per auction once its
    award is sent for approval. Also the contract rules (quantity tolerance, cap on extras), the "relax for testing"
    switch and supplier documents waiting for verification. */
function PolicyCard({policy, onSaved}: {policy: Policy; onSaved: () => void}) {
  const {data, error, setError, reload} = useLoad<Policy>("/bidnet/settings");
  const docs = useLoad<{items: PendingDoc[]}>("/bidnet/compliance/documents");
  const [edit, setEdit] = useState<Policy | null>(null);
  const [busy, setBusy] = useState(false);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const shown = policy;
  const contract = data?.contract ?? {quantity_tolerance: 10, extras_cap: 20};
  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    try { await fn(); setEdit(null); reload(); docs.reload(); onSaved(); } catch (e) { setError(e); } finally { setBusy(false); }
  }
  const save = () => edit && data && act(() => api.request<Policy>("/bidnet/settings", "PUT", {checks: edit.checks, mode: edit.mode, penalty: edit.penalty,
    quantity_tolerance: edit.contract?.quantity_tolerance, extras_cap: edit.contract?.extras_cap, version: data.version}));
  const review = (d: PendingDoc, decision: "verify" | "reject") => act(() => api.request(`/bidnet/compliance/documents/${d.id}/review`, "POST", {version: d.version, decision, note: notes[d.id] ?? ""}));
  return <section className="bn-card" aria-labelledby="bn-cp"><h2 id="bn-cp"><ShieldCheck aria-hidden="true"/>Compliance gate</h2>
    <ErrorMessage error={error || docs.error}/>
    {data?.relaxed && <p className="bn-sla is-overdue" role="alert">Policy relaxed for testing: only “accepted this auction&apos;s terms” is required, with no penalty. Restore the policy before real awards.
      {data.can_manage && <> <Button size="sm" disabled={busy} onClick={() => act(() => api.request("/bidnet/settings/restore", "POST", {version: data.version}))}>Restore policy</Button></>}</p>}
    <p className="bn-muted">{shown.frozen ? "Frozen with this evaluation when the award was sent for approval. " : ""}
      Required: {shown.checks.map(k => shown.labels[k]).join(", ") || "nothing"}. A supplier missing any of these {shown.mode === "exclude" ? "cannot be awarded" : `loses ${shown.penalty} points`}.
      Evidence comes from verified onboarding documents, certificates in Documents, documents suppliers upload in BIDNET once verified, and this auction’s qualification and terms acceptance.</p>
    <p className="bn-muted">Contract rules: awarded quantities may change by up to {contract.quantity_tolerance}% at the bid price; agreed extra items may add up to {contract.extras_cap}% of the awarded items.</p>
    {data?.can_manage && !shown.frozen && !edit && <div className="bn-actions"><Button variant="secondary" size="sm" onClick={() => setEdit({...data, contract})}>Change the company policy</Button>
      {!data.relaxed && <Button variant="secondary" size="sm" disabled={busy} onClick={() => act(() => api.request("/bidnet/settings/relax", "POST", {version: data.version}))}>Relax for testing</Button>}</div>}
    {edit && <div className="bn-form">
      <fieldset className="is-wide"><legend>Required checks</legend>{Object.entries(edit.labels).map(([k, l]) => <label key={k} style={{display: "flex", gap: 6}}>
        <input type="checkbox" checked={edit.checks.includes(k)} onChange={e => setEdit({...edit, checks: e.target.checked ? [...edit.checks, k] : edit.checks.filter(x => x !== k)})}/>{l}</label>)}</fieldset>
      <label>When a check fails<select value={edit.mode} onChange={e => setEdit({...edit, mode: e.target.value as Policy["mode"]})}><option value="penalty">Deduct points</option><option value="exclude">Exclude from award</option></select></label>
      {edit.mode === "penalty" && <label>Penalty (points)<input type="number" min={0} max={100} value={edit.penalty} onChange={e => setEdit({...edit, penalty: Number(e.target.value)})}/></label>}
      <label>Quantity change allowed (± % of bid)<input type="number" min={0} max={50} value={edit.contract?.quantity_tolerance ?? 10} onChange={e => setEdit({...edit, contract: {...contract, ...edit.contract, quantity_tolerance: Number(e.target.value)}})}/></label>
      <label>Cap on extra items (% of award)<input type="number" min={0} max={100} value={edit.contract?.extras_cap ?? 20} onChange={e => setEdit({...edit, contract: {...contract, ...edit.contract, extras_cap: Number(e.target.value)}})}/></label>
      <div className="bn-actions is-wide"><Button disabled={busy} onClick={save}>Save policy</Button><Button variant="secondary" disabled={busy} onClick={() => setEdit(null)}>Cancel</Button>
        <span className="bn-muted">Applies to every auction not yet sent for award approval, and to contracts not yet signed.</span></div></div>}
    {!!docs.data?.items.length && <><h3 className="bn-muted">Supplier documents waiting for verification</h3>
      <ul className="bn-list">{docs.data.items.map(d => <li key={d.id}><span><strong>{d.supplier}</strong> · {d.label}: <a href={`/api/bidnet/compliance/documents/${d.id}/file`}>{d.title}</a>
        <small>{d.filename}{d.expires_on ? ` · valid to ${d.expires_on}` : ""} · uploaded {formatDateTime(d.uploaded_at)}</small></span>
        <span className="bn-actions"><input aria-label={`Note for ${d.supplier}`} placeholder="Note (needed to reject)" value={notes[d.id] ?? ""} onChange={e => setNotes({...notes, [d.id]: e.target.value})}/>
          <Button size="sm" disabled={busy} onClick={() => review(d, "verify")}>Verify</Button><Button size="sm" variant="secondary" disabled={busy || (notes[d.id] ?? "").trim().length < 5} onClick={() => review(d, "reject")}>Reject</Button></span></li>)}</ul></>}
  </section>;
}

/** Recorded supplier deviations (such as not signing a won award). Always recorded and shown; they cost score points
    only if the company turned the deduction on. Buyers decide; nobody is blocked automatically. */
function DeviationsCard({offers, points, canAdd, onChanged}: {offers: Offer[]; points: number; canAdd: boolean; onChanged: () => void}) {
  const [adding, setAdding] = useState("");
  const [form, setForm] = useState({kind: "withdrawn_after_award", note: ""});
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const months = offers.find(o => o.deviations)?.deviations?.months ?? 12;
  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    try { await fn(); setAdding(""); setForm({kind: "withdrawn_after_award", note: ""}); setError(null); onChanged(); } catch (e) { setError(e); } finally { setBusy(false); }
  }
  return <section className="bn-card" aria-labelledby="bn-dv"><h2 id="bn-dv"><AlertTriangle aria-hidden="true"/>Supplier deviations</h2>
    <ErrorMessage error={error}/>
    <p className="bn-muted">Deviations from the last {months} months, such as not signing a won award. {points ? `Each one deducts ${points} points from the score.` : "They do not change the score (the company has not turned on a deduction)."} It is your decision whether to award such a supplier; suppliers are blocked only for severe offences, in the supplier master.</p>
    <ul className="bn-list">{offers.map(o => <li key={o.supplier_id} id={`bn-dev-${o.supplier_id}`} style={{display: "grid", gap: 6}}>
      <span><strong>{o.supplier}</strong> · {o.deviations?.count ? `${o.deviations.count} recorded` : "none recorded"}
        {canAdd && adding !== o.supplier_id && <> <Button size="sm" variant="text" onClick={() => setAdding(o.supplier_id)}>Record a deviation</Button></>}</span>
      {(o.deviations?.items ?? []).map(d => <span key={d.id} className="bn-muted">{DEVIATION_KIND[d.kind] ?? d.label} · {d.note} · {formatDateTime(d.at)} · {d.recorded_by}{d.auction_code ? ` · ${d.auction_code}` : ""}
        {canAdd && <> <input aria-label="Reason to withdraw" placeholder="Reason to withdraw (managers)" value={reasons[d.id] ?? ""} onChange={e => setReasons({...reasons, [d.id]: e.target.value})}/>
          <Button size="sm" variant="secondary" disabled={busy || (reasons[d.id] ?? "").trim().length < 10} onClick={() => act(() => api.request(`/bidnet/deviations/${d.id}/withdraw`, "POST", {version: d.version, reason: reasons[d.id]}))}>Withdraw</Button></>}</span>)}
      {adding === o.supplier_id && <div className="bn-form">
        <label>Kind<select value={form.kind} onChange={e => setForm({...form, kind: e.target.value})}><option value="withdrawn_after_award">Withdrew after the award</option><option value="other">Other deviation</option></select></label>
        <label className="is-wide">What happened (at least 10 characters)<textarea value={form.note} onChange={e => setForm({...form, note: e.target.value})}/></label>
        <div className="bn-actions"><Button size="sm" disabled={busy || form.note.trim().length < 10} onClick={() => act(() => api.request(`/bidnet/suppliers/${o.supplier_id}/deviations`, "POST", form))}>Record</Button>
          <Button size="sm" variant="secondary" disabled={busy} onClick={() => setAdding("")}>Cancel</Button></div></div>}
    </li>)}</ul>
  </section>;
}
