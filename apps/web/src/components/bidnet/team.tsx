"use client";
/* Buyer team for BIDNET: members, lanes, approval limits, and what each BIDNET role may do. */
import {useState} from "react";
import {Plus, ShieldCheck, UserPlus, Users} from "lucide-react";
import {Button} from "@/components/ui/form";
import {StatusBadge} from "@/components/ui/display";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {api} from "@/lib/api";
import {BidnetPage} from "./shell";
import {inr, num, useLoad} from "./common";

type Member = {id: string; user_id: string; name: string; role: string; lane: string; duty: string; approval_limit: string; is_active: boolean; version: number};
type Team = {members: Member[]; roles: Record<string, string[]>; duties: Record<string, string>; lanes: string[]; users: {id: string; name: string}[]; can_manage: boolean};

export function BidnetTeam() {
  const {data, setData, error, setError} = useLoad<Team>("/bidnet/team");
  const [note, setNote] = useState("");
  const [stamp, setStamp] = useState(0);
  if (!data) return <BidnetPage title="Buyer team & roles" intro="Loading…"><ErrorMessage error={error}/></BidnetPage>;
  // The form starts again from the saved team each time the server returns it.
  return <TeamForm key={stamp} data={data} error={error} note={note} onError={e => { setError(e); setNote(""); }}
    onSaved={(d, n) => { setData(d); setError(null); setNote(n); setStamp(s => s + 1); }}/>;
}

function TeamForm({data, error, note, onSaved, onError}: {data: Team; error: unknown; note: string; onSaved: (d: Team, note: string) => void; onError: (e: unknown) => void}) {
  const [rows, setRows] = useState<Member[]>(data.members);
  const [matrix, setMatrix] = useState<Record<string, string[]>>(data.roles);
  const [newRole, setNewRole] = useState("");
  const [form, setForm] = useState({user_id: "", role: Object.keys(data.roles)[0] ?? "", lane: "Procurement", duty: "", approval_limit: 0});
  const [busy, setBusy] = useState(false);
  const roles = Object.keys(matrix);
  const ro = !data.can_manage;
  const taken = new Set(rows.map(r => r.user_id));
  async function run(fn: () => Promise<Team>, done: string) {
    setBusy(true);
    try { onSaved(await fn(), done); } catch (e) { onError(e); setBusy(false); }
  }
  const upd = (id: string, patch: Partial<Member>) => setRows(rows.map(m => m.id === id ? {...m, ...patch} : m));
  const saveMember = (m: Member) => run(() => api.request<Team>(`/bidnet/team/members/${m.id}`, "PUT", {version: m.version, role: m.role, lane: m.lane, duty: m.duty, approval_limit: num(m.approval_limit), is_active: m.is_active}), `${m.name} saved.`);
  const changed = (m: Member) => { const o = data.members.find(x => x.id === m.id); return !!o && (o.role !== m.role || o.lane !== m.lane || o.duty !== m.duty || num(o.approval_limit) !== num(m.approval_limit) || o.is_active !== m.is_active); };
  return <BidnetPage title="Buyer team & roles" intro="Who works on auctions and contracts, their lane in approval chains, what each role may do, and how much each approver may approve. A user's sign-in role still comes from Administration › Users; this sets their BIDNET duties.">
    <ErrorMessage error={error}/>
    {!rows.length && <p className="bn-sla is-soon" role="note">No team yet. Until the first member is added, anyone with the reverse-auction permissions can work in BIDNET; once a team exists, each member&apos;s role decides what they may do. Contract approval steps always need team members in the right lane.</p>}
    <section className="bn-card" aria-labelledby="bn-m"><h2 id="bn-m"><Users aria-hidden="true"/>Team members</h2>
      {!!rows.length && <div className="bn-scroll"><table className="bn-table"><thead><tr><th>Name</th><th>BIDNET role</th><th>Lane</th><th>Duty</th><th className="num">Approval limit (₹)</th><th>Status</th><th/></tr></thead>
        <tbody>{rows.map(m => <tr key={m.id}><td><strong>{m.name}</strong></td>
          <td><select disabled={ro} aria-label={`Role of ${m.name}`} value={m.role} onChange={e => upd(m.id, {role: e.target.value})}>{roles.map(r => <option key={r}>{r}</option>)}</select></td>
          <td><select disabled={ro} aria-label={`Lane of ${m.name}`} value={m.lane} onChange={e => upd(m.id, {lane: e.target.value})}>{data.lanes.map(l => <option key={l}>{l}</option>)}</select></td>
          <td><input disabled={ro} aria-label={`Duty of ${m.name}`} value={m.duty} onChange={e => upd(m.id, {duty: e.target.value})}/></td>
          <td className="num"><input disabled={ro} type="number" min={0} step={50000} aria-label={`Approval limit of ${m.name}`} value={num(m.approval_limit)} onChange={e => upd(m.id, {approval_limit: e.target.value})}/>
            <small className="bn-muted">{num(m.approval_limit) ? `up to ${inr(m.approval_limit)}` : "Reviews only"}</small></td>
          <td><label><input type="checkbox" disabled={ro} checked={m.is_active} onChange={e => upd(m.id, {is_active: e.target.checked})} style={{width: "auto"}}/> <StatusBadge status={m.is_active ? "active" : "inactive"}/></label></td>
          <td>{!ro && <Button variant="text" size="sm" disabled={busy || !changed(m)} onClick={() => saveMember(m)}>Save</Button>}</td></tr>)}</tbody></table></div>}
      {!ro && <><h3 className="bn-muted" style={{display: "flex", gap: 6, alignItems: "center"}}><UserPlus aria-hidden="true" style={{width: 16}}/>Add a member</h3>
        <div className="bn-form"><label>User<select value={form.user_id} onChange={e => setForm({...form, user_id: e.target.value})}><option value="">Choose a user…</option>{data.users.filter(u => !taken.has(u.id)).map(u => <option key={u.id} value={u.id}>{u.name}</option>)}</select></label>
          <label>BIDNET role<select value={form.role} onChange={e => setForm({...form, role: e.target.value})}>{roles.map(r => <option key={r}>{r}</option>)}</select></label>
          <label>Lane<select value={form.lane} onChange={e => setForm({...form, lane: e.target.value})}>{data.lanes.map(l => <option key={l}>{l}</option>)}</select></label>
          <label>Duty<input value={form.duty} onChange={e => setForm({...form, duty: e.target.value})} placeholder="e.g. Auction owner"/></label>
          <label>Approval limit (₹)<input type="number" min={0} step={50000} value={form.approval_limit} onChange={e => setForm({...form, approval_limit: Number(e.target.value)})}/></label></div>
        <div className="bn-actions"><Button icon={UserPlus} disabled={busy || !form.user_id} onClick={() => run(() => api.request<Team>("/bidnet/team/members", "POST", form), "Member added.")}>Add member</Button></div></>}
    </section>
    <section className="bn-card" aria-labelledby="bn-p"><h2 id="bn-p"><ShieldCheck aria-hidden="true"/>Role permissions</h2>
      <div className="bn-scroll"><table className="bn-table"><thead><tr><th>Permission</th>{roles.map(r => <th key={r}>{r}</th>)}</tr></thead>
        <tbody>{Object.entries(data.duties).map(([key, label]) => <tr key={key}><td>{label}</td>{roles.map(r => <td key={r}><input type="checkbox" disabled={ro} style={{width: "auto"}} aria-label={`${r}: ${label}`} checked={matrix[r].includes(key)}
          onChange={e => setMatrix({...matrix, [r]: e.target.checked ? [...matrix[r], key] : matrix[r].filter(x => x !== key)})}/></td>)}</tr>)}</tbody></table></div>
      <p className="bn-muted">Separation of duties: the person who drafts a contract cannot approve it, and an independent approver must approve each award, whatever their limit.</p>
      {!ro && <div className="bn-actions"><input aria-label="New role name" value={newRole} maxLength={60} onChange={e => setNewRole(e.target.value)} placeholder="New role name"/>
        <Button variant="secondary" icon={Plus} disabled={!newRole.trim() || roles.includes(newRole.trim())} onClick={() => { setMatrix({...matrix, [newRole.trim()]: []}); setNewRole(""); }}>Add role</Button>
        <Button disabled={busy} onClick={() => run(() => api.request<Team>("/bidnet/team/roles", "PUT", {roles: matrix}), "Role permissions saved.")}>Save role permissions</Button></div>}
      {note && <p className="bn-note" role="status">{note}</p>}
    </section>
  </BidnetPage>;
}
