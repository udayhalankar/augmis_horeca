"use client";
/* Approval chain builder: swimlanes, steps (some in parallel), and conditions that decide when the chain applies.
   Contracts submitted for approval use the first active chain (lowest priority number) whose conditions hold. */
import {useState} from "react";
import {Copy, Filter, GitBranch, Plus, Rows3, Trash2, Workflow} from "lucide-react";
import {Button} from "@/components/ui/form";
import {StatusBadge} from "@/components/ui/display";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {api} from "@/lib/api";
import {BidnetPage} from "./shell";
import {inr, useLoad} from "./common";

type Step = {id: number; name: string; lane: string; kind: "review" | "approval"; parallel: boolean; assignee_id: string | null; mandatory: boolean; rule: "all" | "min"; min_approvals: number};
type Member = {user_id: string; name: string; lane: string; is_active: boolean};
const STEP = {assignee_id: null, mandatory: false, rule: "all" as const, min_approvals: 0};
type Cond = {id: number; field: "amount" | "category" | "region" | "payment_terms_changed"; op: string; value: string};
type Chain = {id: string | null; name: string; match: "all" | "any"; steps: Omit<Step, "id">[]; conditions: Omit<Cond, "id">[]; priority: number; is_active: boolean; version?: number};
type Data = {items: Chain[]; default: Chain; lanes: string[]; can_manage: boolean};
const FIELDS = {amount: "Contract value (₹, excl. GST)", category: "Product category", region: "Delivery region", payment_terms_changed: "Payment terms changed"} as const;
const OPS: Record<Cond["field"], [string, string][]> = {amount: [[">=", "≥"], ["<", "<"]], category: [["in", "is one of"], ["not_in", "is not one of"]], region: [["is", "is"], ["is_not", "is not"]], payment_terms_changed: [["is", "is"]]};

let next = 1000;
const withIds = (c: Chain) => ({...c, steps: c.steps.map(s => ({...STEP, ...s, id: next++})), conditions: c.conditions.map(x => ({...x, id: next++}))});
const blank = (): ReturnType<typeof withIds> => withIds({id: null, name: "New approval chain", match: "all", priority: 100, is_active: true,
  steps: [{name: "Procurement review", lane: "Procurement", kind: "review", parallel: false, ...STEP}, {name: "Manager approval", lane: "Manager", kind: "approval", parallel: false, ...STEP}],
  conditions: [{field: "amount", op: ">=", value: "500000"}]});

export function BidnetApprovalChains() {
  const {data, error, setError, reload} = useLoad<Data>("/bidnet/chains");
  const [edit, setEdit] = useState<ReturnType<typeof withIds> | null>(null);
  if (!data) return <BidnetPage title="Approval chain builder" intro="Loading…"><ErrorMessage error={error}/></BidnetPage>;
  return <BidnetPage title="Approval chain builder" intro="Decide who approves contracts, in which order, and when. Steps marked “in parallel” next to each other form one stage: choose whether all of them, or at least a number of them, must approve. A mandatory step must always approve, and a step can be given to one named person.">
    <ErrorMessage error={error}/>
    <section className="bn-card"><h2><Workflow aria-hidden="true"/>Chains</h2>
      <p className="bn-muted">A contract uses the first active chain, by priority, whose conditions match it. If none matches, the default chain applies: {data.default.steps.map(s => s.name).join(" → ")}.</p>
      <ul className="bn-list">{data.items.map(c => <li key={c.id}><span><strong>{c.name}</strong><small>Priority {c.priority} · {c.steps.map(s => s.name).join(" → ")} · {c.conditions.length} conditions</small></span>
        <span className="bn-actions"><StatusBadge status={c.is_active ? "active" : "inactive"}/><Button variant="text" size="sm" onClick={() => setEdit(withIds(c))}>{data.can_manage ? "Edit" : "View"}</Button></span></li>)}</ul>
      {!data.items.length && <p className="bn-muted">No chains yet: every contract uses the default chain.</p>}
      {data.can_manage && <div className="bn-actions"><Button variant="secondary" icon={Plus} onClick={() => setEdit(blank())}>New chain</Button></div>}
    </section>
    {edit && <Editor key={String(edit.id) + (edit.version ?? 0)} start={edit} lanes={data.lanes} canManage={data.can_manage} onSaved={() => { setEdit(null); reload(); }} onError={setError}/>}
    <TryIt/>
  </BidnetPage>;
}

function Editor({start, lanes, canManage, onSaved, onError}: {start: ReturnType<typeof withIds>; lanes: string[]; canManage: boolean; onSaved: () => void; onError: (e: unknown) => void}) {
  const [chain, setChain] = useState(start);
  const team = useLoad<{members: Member[]}>("/bidnet/team");
  const members = (team.data?.members ?? []).filter(m => m.is_active);
  const [busy, setBusy] = useState(false);
  const steps = chain.steps, conds = chain.conditions;
  const setSteps = (s: Step[]) => setChain({...chain, steps: s});
  const setConds = (c: Cond[]) => setChain({...chain, conditions: c});
  const upd = (id: number, patch: Partial<Step>) => setSteps(steps.map(s => s.id === id ? {...s, ...patch} : s));
  const move = (i: number, d: number) => { const j = i + d; if (j < 0 || j >= steps.length) return; const c = [...steps]; [c[i], c[j]] = [c[j], c[i]]; setSteps(c); };
  const stages: Step[][] = [];
  steps.forEach((s, i) => { if (s.parallel && i > 0 && steps[i - 1].parallel && stages.length) stages[stages.length - 1].push(s); else stages.push([s]); });
  async function save() {
    setBusy(true);
    const body = {version: chain.version, name: chain.name, match: chain.match, priority: chain.priority, is_active: chain.is_active,
      steps: steps.map(({name, lane, kind, parallel, assignee_id, mandatory, rule, min_approvals}) => ({name, lane, kind, parallel, assignee_id: assignee_id || null, mandatory, rule, min_approvals})), conditions: conds.map(({field, op, value}) => ({field, op, value}))};
    try { await api.request(chain.id ? `/bidnet/chains/${chain.id}` : "/bidnet/chains", chain.id ? "PUT" : "POST", body); onSaved(); } catch (e) { onError(e); } finally { setBusy(false); }
  }
  const ro = !canManage;
  return <>
    <section className="bn-card"><div className="bn-form">
      <label className="is-wide">Chain name<input disabled={ro} value={chain.name} onChange={e => setChain({...chain, name: e.target.value})}/></label>
      <label>Priority (lower is checked first)<input type="number" min={0} disabled={ro} value={chain.priority} onChange={e => setChain({...chain, priority: Number(e.target.value)})}/></label>
      <label>Status<select disabled={ro} value={String(chain.is_active)} onChange={e => setChain({...chain, is_active: e.target.value === "true"})}><option value="true">Active</option><option value="false">Inactive</option></select></label></div></section>
    <div className="bn-grid-2">
      <section className="bn-card" aria-labelledby="bn-st"><h2 id="bn-st"><Rows3 aria-hidden="true"/>Approval steps</h2>
        <div className="bn-scroll"><table className="bn-table"><thead><tr><th>Order</th><th>Step</th><th>Lane</th><th>Decided by</th><th>Kind</th><th>In parallel</th><th>Mandatory</th><th/></tr></thead>
          <tbody>{steps.map((s, i) => <tr key={s.id}><td><button type="button" className="button-text" disabled={ro} aria-label="Move up" onClick={() => move(i, -1)}>↑</button><button type="button" className="button-text" disabled={ro} aria-label="Move down" onClick={() => move(i, 1)}>↓</button></td>
            <td><input aria-label="Step name" disabled={ro} value={s.name} onChange={e => upd(s.id, {name: e.target.value})}/></td>
            <td><select aria-label="Lane" disabled={ro} value={s.lane} onChange={e => upd(s.id, {lane: e.target.value, assignee_id: null})}>{lanes.map(l => <option key={l}>{l}</option>)}</select></td>
            <td><select aria-label="Decided by" disabled={ro} value={s.assignee_id ?? ""} onChange={e => upd(s.id, {assignee_id: e.target.value || null})}>
              {s.lane !== "Custom" && <option value="">Anyone in the {s.lane} lane</option>}{s.lane === "Custom" && <option value="">Choose a person…</option>}
              {members.filter(m => s.lane === "Custom" || m.lane === s.lane).map(m => <option key={m.user_id} value={m.user_id}>{m.name}{s.lane === "Custom" ? ` (${m.lane})` : ""}</option>)}</select></td>
            <td><select aria-label="Kind" disabled={ro} value={s.kind} onChange={e => upd(s.id, {kind: e.target.value as Step["kind"]})}><option value="review">Review</option><option value="approval">Approval (limit applies)</option></select></td>
            <td><input type="checkbox" disabled={ro} aria-label="In parallel" checked={s.parallel} onChange={e => upd(s.id, {parallel: e.target.checked})} style={{width: "auto"}}/></td>
            <td><input type="checkbox" disabled={ro} aria-label="Mandatory" checked={s.mandatory} onChange={e => upd(s.id, {mandatory: e.target.checked})} style={{width: "auto"}}/></td>
            <td style={{whiteSpace: "nowrap"}}><button type="button" className="button-text" disabled={ro} aria-label={`Duplicate ${s.name}`} title="Duplicate" onClick={() => setSteps([...steps.slice(0, i + 1), {...s, id: next++, name: s.name + " (copy)"}, ...steps.slice(i + 1)])}><Copy aria-hidden="true" style={{width: 15}}/></button>
              <button type="button" className="button-text" disabled={ro} aria-label={`Remove ${s.name}`} title="Remove" onClick={() => setSteps(steps.filter(x => x.id !== s.id))}><Trash2 aria-hidden="true" style={{width: 15}}/></button></td></tr>)}</tbody></table></div>
        {stages.some(st => st.length > 1) && <><h3 className="bn-muted">Stage rules</h3><ul className="bn-list">{stages.map((st, i) => st.length > 1 && <li key={st[0].id}>
          <span>Stage {i + 1}: {st.map(s => s.name + (s.mandatory ? " (mandatory)" : "")).join(" + ")}</span>
          <span className="bn-actions"><select aria-label={`Rule for stage ${i + 1}`} disabled={ro} value={st[0].rule} onChange={e => upd(st[0].id, {rule: e.target.value as Step["rule"], min_approvals: e.target.value === "min" ? Math.max(1, st.filter(s => s.mandatory).length) : 0})}>
            <option value="all">All must approve</option><option value="min">At least…</option></select>
            {st[0].rule === "min" && <><input type="number" aria-label={`Minimum approvals for stage ${i + 1}`} disabled={ro} min={1} max={st.length} value={st[0].min_approvals} onChange={e => upd(st[0].id, {min_approvals: Number(e.target.value)})} style={{width: 60}}/>of {st.length} must approve</>}</span></li>)}</ul></>}
        <p className="bn-muted">Whoever decides a step must be an active team member in that lane, or the named person. Custom-lane steps always name a person. Approval steps also need an approval limit at least equal to the contract value.</p>
        {!ro && <div className="bn-actions"><Button variant="secondary" icon={Plus} onClick={() => setSteps([...steps, {id: next++, name: "New step", lane: lanes[0], kind: "review", parallel: false, ...STEP}])}>Add step</Button></div>}
      </section>
      <section className="bn-card" aria-labelledby="bn-co"><h2 id="bn-co"><Filter aria-hidden="true"/>Conditions</h2>
        <p className="bn-muted">Use this chain when <select aria-label="Match" disabled={ro} value={chain.match} onChange={e => setChain({...chain, match: e.target.value as "all" | "any"})}><option value="all">all</option><option value="any">any</option></select> of these are true{conds.length ? ":" : " (no conditions: always)."}</p>
        {conds.map(c => <div key={c.id} className="bn-actions">
          <select aria-label="Field" disabled={ro} value={c.field} onChange={e => { const f = e.target.value as Cond["field"]; setConds(conds.map(x => x.id === c.id ? {...x, field: f, op: OPS[f][0][0], value: f === "payment_terms_changed" ? "true" : ""} : x)); }}>
            {Object.entries(FIELDS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          <select aria-label="Operator" disabled={ro} value={c.op} onChange={e => setConds(conds.map(x => x.id === c.id ? {...x, op: e.target.value} : x))}>{OPS[c.field].map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
          {c.field === "payment_terms_changed" ? <select aria-label="Value" disabled={ro} value={c.value} onChange={e => setConds(conds.map(x => x.id === c.id ? {...x, value: e.target.value} : x))}><option value="true">Yes</option><option value="false">No</option></select>
            : c.field === "region" ? <select aria-label="Value" disabled={ro} value={c.value} onChange={e => setConds(conds.map(x => x.id === c.id ? {...x, value: e.target.value} : x))}><option value="">Choose…</option>{["North", "South", "East", "West"].map(r => <option key={r}>{r}</option>)}</select>
            : <input aria-label="Value" disabled={ro} value={c.value} placeholder={c.field === "amount" ? "₹ amount" : "Comma-separated categories"} onChange={e => setConds(conds.map(x => x.id === c.id ? {...x, value: e.target.value} : x))}/>}
          {!ro && <button type="button" className="button-text" aria-label="Remove condition" onClick={() => setConds(conds.filter(x => x.id !== c.id))}><Trash2 aria-hidden="true" style={{width: 15}}/></button>}</div>)}
        {!ro && <div className="bn-actions"><Button variant="secondary" icon={Plus} onClick={() => setConds([...conds, {id: next++, field: "region", op: "is", value: ""}])}>Add condition</Button></div>}
        <p className="bn-muted">Category is the product category of the contract&apos;s items. Region comes from the receiving warehouse&apos;s state or city.</p>
      </section>
    </div>
    <section className="bn-card" aria-labelledby="bn-sw"><h2 id="bn-sw"><Workflow aria-hidden="true"/>Swimlanes</h2>
      <div className="bn-lanes">{lanes.map(l => <div key={l} className="bn-lane"><header>{l}</header><div className="bn-lane-steps">
        {stages.map((stage, i) => stage.filter(s => s.lane === l).map(s => <span key={s.id} className={`bn-chip${stage.length > 1 ? " is-parallel" : ""}`}>Stage {i + 1} · {s.name}{stage.length > 1 && <GitBranch aria-label="In parallel" style={{width: 14}}/>}</span>))}
        {!steps.some(s => s.lane === l) && <span className="bn-muted">No steps</span>}</div></div>)}</div>
      <p className="bn-muted">{stages.length} stages: {stages.map(st => st.map(s => s.name).join(" + ") + (st.length > 1 ? ` [${st[0].rule === "min" ? `${st[0].min_approvals} of ${st.length}` : "all"}]` : "")).join(" → ")}</p>
      {!ro && <div className="bn-actions"><Button disabled={busy || !steps.length || !chain.name.trim()} onClick={save}>Save chain</Button></div>}
    </section>
  </>;
}

function TryIt() {
  const [test, setTest] = useState({amount: 1068000, category: "", region: "West", payment_terms_changed: false});
  const [result, setResult] = useState<{chain: Chain; stages: Chain["steps"][]} | null>(null);
  const [error, setError] = useState<unknown>(null);
  async function run() { try { setResult(await api.request("/bidnet/chains/test", "POST", test)); setError(null); } catch (e) { setError(e); } }
  return <section className="bn-card"><h2><Filter aria-hidden="true"/>Try it</h2>
    <ErrorMessage error={error}/>
    <div className="bn-form"><label>Contract value (₹)<input type="number" value={test.amount} onChange={e => setTest({...test, amount: Number(e.target.value)})}/></label>
      <label>Category<input value={test.category} onChange={e => setTest({...test, category: e.target.value})} placeholder="e.g. Kitchen equipment"/></label>
      <label>Region<select value={test.region} onChange={e => setTest({...test, region: e.target.value})}>{["North", "South", "East", "West"].map(r => <option key={r}>{r}</option>)}</select></label>
      <label>Payment terms changed<select value={String(test.payment_terms_changed)} onChange={e => setTest({...test, payment_terms_changed: e.target.value === "true"})}><option value="false">No</option><option value="true">Yes</option></select></label></div>
    <div className="bn-actions"><Button variant="secondary" onClick={run}>Check which chain applies</Button></div>
    {result && <p className="bn-note">A contract of {inr(test.amount)} goes through “{result.chain.name}”: {result.stages.map(st => st.map(s => s.name).join(" + ")).join(" → ")}.</p>}
  </section>;
}
