"use client";
/* Buyer team for BIDNET: members, what each role may do, approvers and their limits. Preview. */
import {useState} from "react";
import {ShieldCheck, UserPlus, Users} from "lucide-react";
import {Button} from "@/components/ui/form";
import {StatusBadge} from "@/components/ui/display";
import {BidnetPage} from "./shell";
import {PERMISSIONS, ROLE_MATRIX, TEAM, inr} from "./demo";

const ROLES = Object.keys(ROLE_MATRIX);

export function BidnetTeam() {
  const [team, setTeam] = useState(TEAM);
  const [matrix, setMatrix] = useState(ROLE_MATRIX);
  const [form, setForm] = useState({name: "", role: ROLES[0], limit: 0});
  const [note, setNote] = useState("");
  const upd = (i: number, patch: Partial<typeof TEAM[number]>) => setTeam(team.map((m, j) => j === i ? {...m, ...patch} : m));
  return <BidnetPage title="Buyer team & roles" intro="Who works on auctions and contracts, what each role may do, and how much each approver may approve. A user's sign-in role still comes from Administration › Users; this sets their BIDNET duties.">
    <section className="bn-card" aria-labelledby="bn-m"><h2 id="bn-m"><Users aria-hidden="true"/>Team members</h2>
      <div className="bn-scroll"><table className="bn-table"><thead><tr><th>Name</th><th>BIDNET role</th><th>Duty</th><th className="num">Approval limit</th><th>Status</th><th/></tr></thead>
        <tbody>{team.map((m, i) => <tr key={m.name}><td><strong>{m.name}</strong></td>
          <td><select aria-label={`Role of ${m.name}`} value={m.role} onChange={e => upd(i, {role: e.target.value})}>{ROLES.map(r => <option key={r}>{r}</option>)}</select></td><td>{m.duty}</td>
          <td className="num"><input type="number" min={0} step={50000} aria-label={`Approval limit of ${m.name}`} value={m.limit} onChange={e => upd(i, {limit: Number(e.target.value)})}/>
            <small className="bn-muted">{m.limit ? `up to ${inr(m.limit)}` : "Not an approver"}</small></td>
          <td><StatusBadge status={m.active ? "active" : "inactive"}/></td>
          <td><Button variant="text" size="sm" onClick={() => upd(i, {active: !m.active})}>{m.active ? "Deactivate" : "Activate"}</Button></td></tr>)}</tbody></table></div>
      <h3 className="bn-muted" style={{display: "flex", gap: 6, alignItems: "center"}}><UserPlus aria-hidden="true" style={{width: 16}}/>Add a member</h3>
      <div className="bn-form"><label>Name<input value={form.name} onChange={e => setForm({...form, name: e.target.value})} placeholder="Choose an existing user"/></label>
        <label>BIDNET role<select value={form.role} onChange={e => setForm({...form, role: e.target.value})}>{ROLES.map(r => <option key={r}>{r}</option>)}</select></label>
        <label>Approval limit (₹)<input type="number" min={0} step={50000} value={form.limit} onChange={e => setForm({...form, limit: Number(e.target.value)})}/></label></div>
      <div className="bn-actions"><Button icon={UserPlus} disabled={form.name.trim().length < 2} onClick={() => { setTeam([...team, {name: form.name.trim(), role: form.role, duty: "—", limit: form.limit, active: true}]); setForm({...form, name: "", limit: 0}); }}>Add member</Button></div>
    </section>
    <section className="bn-card" aria-labelledby="bn-p"><h2 id="bn-p"><ShieldCheck aria-hidden="true"/>Role permissions</h2>
      <div className="bn-scroll"><table className="bn-table"><thead><tr><th>Permission</th>{ROLES.map(r => <th key={r}>{r}</th>)}</tr></thead>
        <tbody>{PERMISSIONS.map((p, pi) => <tr key={p}><td>{p}</td>{ROLES.map(r => <td key={r}><input type="checkbox" style={{width: "auto"}} aria-label={`${r}: ${p}`} checked={matrix[r][pi]}
          onChange={e => setMatrix({...matrix, [r]: matrix[r].map((v, i) => i === pi ? e.target.checked : v)})}/></td>)}</tr>)}</tbody></table></div>
      <p className="bn-muted">Separation of duties: the person who owns an auction cannot approve its award, whatever their limit.</p>
      <div className="bn-actions"><Button onClick={() => setNote(`Preview: ${team.length} members and the role permissions would be saved.`)}>Save team and roles</Button></div>
      {note && <p className="bn-note" role="status">{note}</p>}
    </section>
  </BidnetPage>;
}
