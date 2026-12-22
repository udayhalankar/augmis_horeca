"use client";
/* Approval chain builder: swimlanes, steps (some in parallel), and conditions that decide when the chain applies. Preview. */
import {useState} from "react";
import {Copy, Filter, GitBranch, Plus, Rows3, Trash2, Workflow} from "lucide-react";
import {Button} from "@/components/ui/form";
import {BidnetPage} from "./shell";
import {inr} from "./demo";

const LANES = ["Procurement", "Manager", "Legal", "Finance"];
type Step = {id: number; name: string; lane: string; parallel: boolean};
type Cond = {id: number; field: "amount" | "category" | "region" | "payment_terms_changed"; op: string; value: string};
const FIELDS = {amount: "Award amount", category: "Category", region: "Region", payment_terms_changed: "Payment terms changed"} as const;
const OPS: Record<Cond["field"], string[]> = {amount: ["≥", "<"], category: ["is one of", "is not one of"], region: ["is", "is not"], payment_terms_changed: ["is"]};
const CATEGORIES = ["Kitchen equipment", "Tableware & buffet", "Cleaning & hygiene", "Amenities & linen", "Disposables & packaging", "Food & beverage"];

let next = 100;
export function BidnetApprovalChains() {
  const [name, setName] = useState("Awards and contracts above ₹5 lakh");
  const [steps, setSteps] = useState<Step[]>([
    {id: 1, name: "Procurement review", lane: "Procurement", parallel: false}, {id: 2, name: "Manager approval", lane: "Manager", parallel: false},
    {id: 3, name: "Legal review", lane: "Legal", parallel: true}, {id: 4, name: "Finance approval", lane: "Finance", parallel: true}]);
  const [conds, setConds] = useState<Cond[]>([{id: 1, field: "amount", op: "≥", value: "500000"}, {id: 2, field: "category", op: "is one of", value: "Kitchen equipment, Amenities & linen"}]);
  const [match, setMatch] = useState<"all" | "any">("all");
  const [test, setTest] = useState({amount: 1068000, category: "Kitchen equipment", region: "West", payment: false});
  const [note, setNote] = useState("");
  const add = () => setSteps([...steps, {id: next++, name: "New step", lane: "Procurement", parallel: false}]);
  const upd = (id: number, patch: Partial<Step>) => setSteps(steps.map(s => s.id === id ? {...s, ...patch} : s));
  const move = (i: number, d: number) => { const j = i + d; if (j < 0 || j >= steps.length) return; const c = [...steps]; [c[i], c[j]] = [c[j], c[i]]; setSteps(c); };
  const holds = (c: Cond) => {
    if (c.field === "amount") { const v = Number(c.value) || 0; return c.op === "≥" ? test.amount >= v : test.amount < v; }
    if (c.field === "category") { const list = c.value.split(",").map(x => x.trim().toLowerCase()); const has = list.includes(test.category.toLowerCase()); return c.op === "is one of" ? has : !has; }
    if (c.field === "region") { const same = test.region.toLowerCase() === c.value.trim().toLowerCase(); return c.op === "is" ? same : !same; }
    return String(test.payment) === c.value;
  };
  const applies = conds.length === 0 || (match === "all" ? conds.every(holds) : conds.some(holds));
  // Consecutive parallel steps form one stage that runs together.
  const stages: Step[][] = [];
  steps.forEach((s, i) => { if (s.parallel && i > 0 && steps[i - 1].parallel && stages.length) stages[stages.length - 1].push(s); else stages.push([s]); });

  return <BidnetPage title="Approval chain builder" intro="Decide who approves what, in which order, and when. Steps marked “in parallel” next to each other run at the same time; the chain moves on when all of them approve.">
    <section className="bn-card"><label className="bn-form"><span className="is-wide" style={{display: "grid", gap: 4, fontWeight: 600}}>Chain name<input value={name} onChange={e => setName(e.target.value)}/></span></label></section>
    <div className="bn-grid-2">
      <section className="bn-card" aria-labelledby="bn-st"><h2 id="bn-st"><Rows3 aria-hidden="true"/>Approval steps</h2>
        <div className="bn-scroll"><table className="bn-table"><thead><tr><th>Order</th><th>Step</th><th>Lane</th><th>In parallel</th><th/></tr></thead>
          <tbody>{steps.map((s, i) => <tr key={s.id}><td><button type="button" className="button-text" aria-label="Move up" onClick={() => move(i, -1)}>↑</button><button type="button" className="button-text" aria-label="Move down" onClick={() => move(i, 1)}>↓</button></td>
            <td><input aria-label="Step name" value={s.name} onChange={e => upd(s.id, {name: e.target.value})}/></td>
            <td><select aria-label="Lane" value={s.lane} onChange={e => upd(s.id, {lane: e.target.value})}>{LANES.map(l => <option key={l}>{l}</option>)}</select></td>
            <td><input type="checkbox" aria-label="In parallel" checked={s.parallel} onChange={e => upd(s.id, {parallel: e.target.checked})} style={{width: "auto"}}/></td>
            <td style={{whiteSpace: "nowrap"}}><button type="button" className="button-text" aria-label={`Duplicate ${s.name}`} title="Duplicate" onClick={() => setSteps([...steps.slice(0, i + 1), {...s, id: next++, name: s.name + " (copy)"}, ...steps.slice(i + 1)])}><Copy aria-hidden="true" style={{width: 15}}/></button>
              <button type="button" className="button-text" aria-label={`Remove ${s.name}`} title="Remove" onClick={() => setSteps(steps.filter(x => x.id !== s.id))}><Trash2 aria-hidden="true" style={{width: 15}}/></button></td></tr>)}</tbody></table></div>
        <div className="bn-actions"><Button variant="secondary" icon={Plus} onClick={add}>Add step</Button></div>
      </section>
      <section className="bn-card" aria-labelledby="bn-co"><h2 id="bn-co"><Filter aria-hidden="true"/>Conditions</h2>
        <p className="bn-muted">Use this chain when <select aria-label="Match" value={match} onChange={e => setMatch(e.target.value as "all" | "any")}><option value="all">all</option><option value="any">any</option></select> of these are true:</p>
        {conds.map(c => <div key={c.id} className="bn-actions">
          <select aria-label="Field" value={c.field} onChange={e => { const f = e.target.value as Cond["field"]; setConds(conds.map(x => x.id === c.id ? {...x, field: f, op: OPS[f][0], value: f === "payment_terms_changed" ? "true" : ""} : x)); }}>
            {Object.entries(FIELDS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          <select aria-label="Operator" value={c.op} onChange={e => setConds(conds.map(x => x.id === c.id ? {...x, op: e.target.value} : x))}>{OPS[c.field].map(o => <option key={o}>{o}</option>)}</select>
          {c.field === "payment_terms_changed" ? <select aria-label="Value" value={c.value} onChange={e => setConds(conds.map(x => x.id === c.id ? {...x, value: e.target.value} : x))}><option value="true">Yes</option><option value="false">No</option></select>
            : <input aria-label="Value" value={c.value} placeholder={c.field === "amount" ? "₹ amount" : c.field === "category" ? "Comma-separated categories" : "e.g. West"} onChange={e => setConds(conds.map(x => x.id === c.id ? {...x, value: e.target.value} : x))}/>}
          <button type="button" className="button-text" aria-label="Remove condition" onClick={() => setConds(conds.filter(x => x.id !== c.id))}><Trash2 aria-hidden="true" style={{width: 15}}/></button></div>)}
        <div className="bn-actions"><Button variant="secondary" icon={Plus} onClick={() => setConds([...conds, {id: next++, field: "region", op: "is", value: ""}])}>Add condition</Button></div>
        <h3 className="bn-muted">Try it</h3>
        <div className="bn-form"><label>Award amount (₹)<input type="number" value={test.amount} onChange={e => setTest({...test, amount: Number(e.target.value)})}/></label>
          <label>Category<select value={test.category} onChange={e => setTest({...test, category: e.target.value})}>{CATEGORIES.map(c => <option key={c}>{c}</option>)}</select></label>
          <label>Region<select value={test.region} onChange={e => setTest({...test, region: e.target.value})}>{["North", "South", "East", "West"].map(r => <option key={r}>{r}</option>)}</select></label>
          <label>Payment terms changed<select value={String(test.payment)} onChange={e => setTest({...test, payment: e.target.value === "true"})}><option value="false">No</option><option value="true">Yes</option></select></label></div>
        <p className={applies ? "bn-note" : "bn-muted"}>{applies ? `An award of ${inr(test.amount)} in ${test.category} goes through this chain.` : `An award of ${inr(test.amount)} in ${test.category} does not match: it uses the default chain.`}</p>
      </section>
    </div>
    <section className="bn-card" aria-labelledby="bn-sw"><h2 id="bn-sw"><Workflow aria-hidden="true"/>Swimlanes</h2>
      <div className="bn-lanes">{LANES.map(l => <div key={l} className="bn-lane"><header>{l}</header><div className="bn-lane-steps">
        {stages.map((stage, i) => stage.filter(s => s.lane === l).map(s => <span key={s.id} className={`bn-chip${stage.length > 1 ? " is-parallel" : ""}`}>Stage {i + 1} · {s.name}{stage.length > 1 && <GitBranch aria-label="In parallel" style={{width: 14}}/>}</span>))}
        {!steps.some(s => s.lane === l) && <span className="bn-muted">No steps</span>}</div></div>)}</div>
      <p className="bn-muted">{stages.length} stages: {stages.map(st => st.map(s => s.name).join(" + ")).join(" → ")}</p>
      <div className="bn-actions"><Button onClick={() => setNote(`Preview: “${name}” would be saved with ${steps.length} steps and ${conds.length} conditions.`)}>Save workflow</Button></div>
      {note && <p className="bn-note" role="status">{note}</p>}
    </section>
  </BidnetPage>;
}
