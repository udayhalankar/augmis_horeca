"use client";
/* BIDNET sourcing rules at three levels: company (admin: value, allowed range, lock), the buyer's own defaults, and
   per auction (set in the auction set-up). An auction value beats the buyer's, the buyer's beats the company's,
   except where the company locked a rule. */
import {useState} from "react";
import {Lock, Save, ShieldCheck} from "lucide-react";
import {Button} from "@/components/ui/form";
import {StatusBadge} from "@/components/ui/display";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {api} from "@/lib/api";
import {BidnetPage} from "./shell";
import {useLoad} from "./common";

export type RuleKind = "int" | "money" | "bool" | "choice" | "user";
export type RuleSpec = {key: string; label: string; kind: RuleKind; default: unknown; choices: string[] | null; hard_min: string | number | null; hard_max: string | number | null;
  levels: ("company" | "buyer" | "auction")[]; group: string; help: string};
export type CompanyRule = {value: unknown; min: string | number | null; max: string | number | null; locked: boolean};
export type RulesView = {catalog: RuleSpec[]; company: Record<string, CompanyRule>; company_version: number; buyer: Record<string, unknown>; buyer_version: number; buyer_id: string;
  effective: Record<string, unknown>; sources: Record<string, "company" | "buyer" | "auction">; can_manage: boolean; can_buyer: boolean; buyer_name: string};
type Team = {members: {user_id: string; name: string; is_active: boolean}[]};

export const SOURCE: Record<string, string> = {company: "Company rule", buyer: "Buyer default", auction: "This auction"};
export const CHOICE: Record<string, string> = {off: "Off", optional: "Optional", required: "Required", fixed: "Fixed amount", percent: "% of starting value"};
/** Always on: these are controls, not rules, and cannot be switched off anywhere. */
export const ALWAYS_ON = ["The winning bid is binding: it is a firm offer for the bid validity period.",
  "An auction PO is released only after the supplier's signed acceptance (also when the document is a purchase order).",
  "Awarding the next bidder needs a fresh compliance check and a fresh award approval.",
  "Supplier deviations (such as not signing) are always recorded.",
  "Nothing is deleted: a cancelled PO or contract is kept for audit.",
  "A withdrawn award cancels its contract and PO together; the contract is drafted automatically when the award is approved."];

export function showValue(spec: RuleSpec, value: unknown, people: Record<string, string> = {}) {
  if (spec.kind === "bool") return value ? "Yes" : "No";
  if (spec.kind === "choice") return CHOICE[String(value)] ?? String(value);
  if (spec.kind === "user") return value ? people[String(value)] ?? "A team member" : "Nobody else";
  return value === null || value === undefined || value === "" ? "—" : String(value);
}

/** One input for a rule value. Empty text means "not set" where allowed. */
export function RuleInput({spec, value, onChange, disabled, people, allowEmpty = false, min, max}: {spec: RuleSpec; value: unknown; onChange: (v: unknown) => void; disabled?: boolean;
  people?: {id: string; name: string}[]; allowEmpty?: boolean; min?: string | number | null; max?: string | number | null}) {
  const label = spec.label;
  if (spec.kind === "bool") return <select aria-label={label} disabled={disabled} value={value === undefined || value === null ? "" : value ? "yes" : "no"}
    onChange={e => onChange(e.target.value === "" ? undefined : e.target.value === "yes")}>
    {allowEmpty && <option value="">Use the default</option>}<option value="yes">Yes</option><option value="no">No</option></select>;
  if (spec.kind === "choice") return <select aria-label={label} disabled={disabled} value={value === undefined || value === null ? "" : String(value)} onChange={e => onChange(e.target.value || undefined)}>
    {allowEmpty && <option value="">Use the default</option>}{(spec.choices ?? []).map(c => <option key={c} value={c}>{CHOICE[c] ?? c}</option>)}</select>;
  if (spec.kind === "user") return <select aria-label={label} disabled={disabled} value={value ? String(value) : ""} onChange={e => onChange(e.target.value || (allowEmpty ? undefined : null))}>
    <option value="">{allowEmpty ? "Use the default" : "Nobody else"}</option>{(people ?? []).map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select>;
  return <input aria-label={label} disabled={disabled} type="number" step={spec.kind === "int" ? 1 : 0.01} min={min ?? spec.hard_min ?? undefined} max={max ?? spec.hard_max ?? undefined}
    placeholder={allowEmpty ? "Default" : ""} value={value === undefined || value === null ? "" : String(value)}
    onChange={e => onChange(e.target.value === "" ? undefined : spec.kind === "int" ? Number(e.target.value) : e.target.value)}/>;
}

const groups = (catalog: RuleSpec[]) => catalog.reduce<Record<string, RuleSpec[]>>((acc, r) => { (acc[r.group] ??= []).push(r); return acc; }, {});
const range = (spec: RuleSpec, rule: CompanyRule) => spec.kind === "int" || spec.kind === "money" ? `${rule.min ?? spec.hard_min} to ${rule.max ?? spec.hard_max}` : "";

export function BidnetRules() {
  const {data, setData, error, setError} = useLoad<RulesView>("/bidnet/rules");
  const team = useLoad<Team>("/bidnet/team");
  const [tab, setTab] = useState<"company" | "buyer">("buyer");
  const [note, setNote] = useState("");
  const [stamp, setStamp] = useState(0);
  if (!data) return <BidnetPage title="Sourcing rules" intro="Loading…"><ErrorMessage error={error}/></BidnetPage>;
  const people = (team.data?.members ?? []).filter(m => m.is_active).map(m => ({id: m.user_id, name: m.name}));
  const saved = (d: RulesView, n: string) => { setData(d); setError(null); setNote(n); setStamp(s => s + 1); };
  const failed = (e: unknown) => { setError(e); setNote(""); };
  return <BidnetPage title="Sourcing rules" intro="Rules for bid commitment, supplier response, re-awards and deviations. An auction's own value beats the buyer's default, and the buyer's default beats the company rule, except where the company locked a rule. Published auctions keep the rules they were published with.">
    <div className="bn-actions" role="tablist">
      <Button variant={tab === "buyer" ? "primary" : "secondary"} onClick={() => setTab("buyer")}>Buyer defaults{data.buyer_name ? ` · ${data.buyer_name}` : ""}</Button>
      <Button variant={tab === "company" ? "primary" : "secondary"} icon={ShieldCheck} onClick={() => setTab("company")}>Company rules</Button>
    </div>
    {note && <p className="bn-note">{note}</p>}
    <ErrorMessage error={error}/>
    {tab === "company"
      ? <CompanyForm key={`c${stamp}`} data={data} people={people} onSaved={saved} onError={failed}/>
      : <BuyerForm key={`b${stamp}`} data={data} people={people} onSaved={saved} onError={failed}/>}
    <section className="bn-card"><h3>Always on</h3><p className="bn-muted">These are controls, not rules. They apply to every auction and cannot be switched off.</p>
      <ul>{ALWAYS_ON.map(t => <li key={t}>{t}</li>)}</ul></section>
  </BidnetPage>;
}

function CompanyForm({data, people, onSaved, onError}: {data: RulesView; people: {id: string; name: string}[]; onSaved: (d: RulesView, n: string) => void; onError: (e: unknown) => void}) {
  const [rules, setRules] = useState<Record<string, CompanyRule>>(data.company);
  const [busy, setBusy] = useState(false);
  const ro = !data.can_manage;
  const upd = (key: string, patch: Partial<CompanyRule>) => setRules({...rules, [key]: {...rules[key], ...patch}});
  async function save() {
    setBusy(true);
    try { onSaved(await api.request<RulesView>("/bidnet/rules/company", "PUT", {version: data.company_version, rules}), "Company rules saved. New auctions use them; published auctions keep theirs."); }
    catch (e) { onError(e); } finally { setBusy(false); }
  }
  return <section className="bn-card">
    <h3>Company rules</h3>
    <p className="bn-muted">{ro ? "Only a BIDNET manager can change company rules." : "Set each value, the range buyers and auctions may use, and lock a rule so nobody can change it."}</p>
    <div className="bn-scroll"><table className="bn-table">
      <thead><tr><th>Rule</th><th>Value</th><th>Lowest allowed</th><th>Highest allowed</th><th>Locked</th></tr></thead>
      {Object.entries(groups(data.catalog)).map(([group, specs]) => <tbody key={group}>
        <tr><th colSpan={5}>{group}</th></tr>
        {specs.map(spec => { const rule = rules[spec.key]; const numeric = spec.kind === "int" || spec.kind === "money";
          return <tr key={spec.key}>
            <td><strong>{spec.label}</strong>{spec.help && <small className="bn-muted" style={{display: "block"}}>{spec.help}</small>}
              <small className="bn-muted" style={{display: "block"}}>Set by: {spec.levels.map(l => l === "company" ? "company" : l === "buyer" ? "buyer" : "auction").join(", ")}</small></td>
            <td><RuleInput spec={spec} value={rule.value} disabled={ro} people={people} min={rule.min} max={rule.max} onChange={v => upd(spec.key, {value: v ?? (spec.kind === "user" ? null : rule.value)})}/></td>
            <td>{numeric ? <input type="number" disabled={ro} aria-label={`${spec.label} lowest`} value={String(rule.min ?? "")} min={spec.hard_min ?? undefined} max={spec.hard_max ?? undefined}
              onChange={e => upd(spec.key, {min: spec.kind === "int" ? Number(e.target.value) : e.target.value})}/> : "—"}</td>
            <td>{numeric ? <input type="number" disabled={ro} aria-label={`${spec.label} highest`} value={String(rule.max ?? "")} min={spec.hard_min ?? undefined} max={spec.hard_max ?? undefined}
              onChange={e => upd(spec.key, {max: spec.kind === "int" ? Number(e.target.value) : e.target.value})}/> : "—"}</td>
            <td>{spec.levels.length > 1 ? <input type="checkbox" disabled={ro} aria-label={`Lock ${spec.label}`} checked={rule.locked} onChange={e => upd(spec.key, {locked: e.target.checked})}/> : "Company only"}</td>
          </tr>; })}
      </tbody>)}
    </table></div>
    {!ro && <div className="bn-actions"><Button icon={Save} disabled={busy} onClick={save}>Save company rules</Button></div>}
  </section>;
}

function BuyerForm({data, people, onSaved, onError}: {data: RulesView; people: {id: string; name: string}[]; onSaved: (d: RulesView, n: string) => void; onError: (e: unknown) => void}) {
  const [values, setValues] = useState<Record<string, unknown>>(data.buyer);
  const [busy, setBusy] = useState(false);
  const ro = !data.can_buyer;
  const names = Object.fromEntries(people.map(p => [p.id, p.name]));
  const specs = data.catalog.filter(s => s.levels.includes("buyer"));
  async function save() {
    setBusy(true);
    const clean = Object.fromEntries(Object.entries(values).filter(([k, v]) => v !== undefined && v !== null && v !== "" && !data.company[k]?.locked));
    try { onSaved(await api.request<RulesView>("/bidnet/rules/buyer", "PUT", {version: data.buyer_version, values: clean}), "Buyer defaults saved. New auctions start from them."); }
    catch (e) { onError(e); } finally { setBusy(false); }
  }
  return <section className="bn-card">
    <h3>Buyer defaults{data.buyer_name ? ` for ${data.buyer_name}` : ""}</h3>
    <p className="bn-muted">Leave a rule on &quot;default&quot; to use the company rule. Locked rules are set by the company.</p>
    <div className="bn-scroll"><table className="bn-table">
      <thead><tr><th>Rule</th><th>Company rule</th><th>Your default</th><th>In use</th></tr></thead>
      {Object.entries(groups(specs)).map(([group, list]) => <tbody key={group}>
        <tr><th colSpan={4}>{group}</th></tr>
        {list.map(spec => { const rule = data.company[spec.key];
          return <tr key={spec.key}>
            <td><strong>{spec.label}</strong>{spec.help && <small className="bn-muted" style={{display: "block"}}>{spec.help}</small>}</td>
            <td>{showValue(spec, rule.value, names)}{range(spec, rule) && <small className="bn-muted" style={{display: "block"}}>Allowed {range(spec, rule)}</small>}</td>
            <td>{rule.locked ? <span className="bn-chip"><Lock size={14}/> Locked by the company</span>
              : <RuleInput spec={spec} value={values[spec.key]} allowEmpty disabled={ro} people={people} min={rule.min} max={rule.max} onChange={v => setValues({...values, [spec.key]: v})}/>}</td>
            <td>{showValue(spec, data.effective[spec.key], names)} <StatusBadge status={data.sources[spec.key]} tone={data.sources[spec.key] === "buyer" ? "success" : "neutral"}>{SOURCE[data.sources[spec.key]]}</StatusBadge></td>
          </tr>; })}
      </tbody>)}
    </table></div>
    {!ro && <div className="bn-actions"><Button icon={Save} disabled={busy} onClick={save}>Save my defaults</Button></div>}
  </section>;
}
