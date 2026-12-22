'use client';
/* Sourcing rules for one auction: starts from the buyer's defaults and the company rules; values set here apply to this
   auction only and are frozen when it is published. Locked company rules cannot be changed. */
import {useEffect, useState} from 'react';
import {api} from '@/lib/api';
import {ErrorMessage} from '@/components/masters/master-workspace';
import {RuleInput, SOURCE, showValue, type RulesView} from '@/components/bidnet/rules';

export function AuctionRulesSection({value, onChange, frozen}: {value: Record<string, unknown>; onChange: (v: Record<string, unknown>) => void; frozen?: {values: Record<string, unknown>; sources: Record<string, string>} | null}) {
  const [view, setView] = useState<RulesView | null>(null);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => { let live = true; api.request<RulesView>('/bidnet/rules').then(v => { if (live) setView(v); }).catch(e => { if (live) setError(e); }); return () => { live = false; }; }, []);
  if (!view) return <section><h3>Sourcing rules</h3><ErrorMessage error={error}/>{!error && <p className="muted">Loading the rules…</p>}</section>;
  const specs = view.catalog.filter(s => s.levels.includes('auction'));
  const set = (key: string, v: unknown) => { const next = {...value}; if (v === undefined || v === null || v === '') delete next[key]; else next[key] = v; onChange(next); };
  return <section><h3>Sourcing rules</h3>
    <p className="muted">The winning bid is binding: it is a firm offer for the bid validity period, and the supplier must sign the contract or PO before it is released. These rules start from your buyer defaults and the company rules. A value set here applies to this auction only and is frozen when the auction is published. Locked rules are set by the company.</p>
    <ErrorMessage error={error}/>
    <div className="bn-scroll"><table className="bn-table">
      <thead><tr><th>Rule</th><th>Default</th><th>This auction</th></tr></thead>
      <tbody>{specs.map(spec => { const rule = view.company[spec.key]; const source = view.sources[spec.key];
        return <tr key={spec.key}>
          <td><strong>{spec.label}</strong>{spec.help && <small className="muted" style={{display: 'block'}}>{spec.help}</small>}</td>
          <td>{showValue(spec, view.effective[spec.key])} <small className="muted">({SOURCE[source]})</small>
            {frozen && frozen.sources[spec.key] === 'auction' && <small className="muted" style={{display: 'block'}}>Published with {showValue(spec, frozen.values[spec.key])}</small>}</td>
          <td>{rule.locked ? <span className="muted">Locked by the company</span>
            : <RuleInput spec={spec} value={value[spec.key]} allowEmpty min={rule.min} max={rule.max} onChange={v => set(spec.key, v)}/>}</td>
        </tr>; })}</tbody>
    </table></div>
  </section>;
}

/** The overrides an auction was saved with: the values whose source was the auction itself. */
export function savedOverrides(rules?: {values: Record<string, unknown>; sources: Record<string, string>} | null) {
  if (!rules) return {};
  return Object.fromEntries(Object.entries(rules.sources).filter(([, s]) => s === 'auction').map(([k]) => [k, rules.values[k]]));
}

type Deposit = {id: string; supplier_id: string; supplier: string; amount: string; reference: string; received_on: string; status: 'received' | 'refunded' | 'forfeit_recorded'; note: string; version: number};
type Deposits = {terms: {required: boolean; amount: string} | null; items: Deposit[]; suppliers: {id: string; name: string}[]};
const DEPOSIT_STATUS: Record<Deposit['status'], string> = {received: 'Received', refunded: 'Refunded', forfeit_recorded: 'Forfeit recorded'};

/** Bid deposits (EMD) for one auction. Recorded only: the money moves outside the system. */
export function AuctionDepositsPanel({auctionId}: {auctionId: string}) {
  const [data, setData] = useState<Deposits | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({supplier_id: '', amount: '', reference: '', received_on: '', note: ''});
  const [edits, setEdits] = useState<Record<string, {status: Deposit['status']; note: string}>>({});
  useEffect(() => { let live = true; api.request<Deposits>(`/bidnet/auctions/${auctionId}/deposits`).then(d => { if (live) setData(d); }).catch(e => { if (live) setError(e); }); return () => { live = false; }; }, [auctionId]);
  if (!data) return error ? <ErrorMessage error={error}/> : null;
  if (!data.terms && !data.items.length) return null;
  async function act(fn: () => Promise<Deposits>) {
    setBusy(true);
    try { setData(await fn()); setError(null); setForm({supplier_id: '', amount: '', reference: '', received_on: '', note: ''}); setEdits({}); } catch (e) { setError(e); } finally { setBusy(false); }
  }
  const paid = new Set(data.items.map(d => d.supplier_id));
  return <section><h3>Bid deposits (EMD)</h3>
    {data.terms && <p className="muted">{data.terms.required ? 'Required' : 'Optional'}: ₹{data.terms.amount} per bidder.{data.terms.required ? ' A supplier without a recorded deposit cannot bid.' : ''} Recorded only; collect and refund the money outside the system.</p>}
    <ErrorMessage error={error}/>
    {!!data.items.length && <div className="bn-scroll"><table className="bn-table"><thead><tr><th>Supplier</th><th className="num">Amount</th><th>Reference</th><th>Received</th><th>Status</th><th/></tr></thead>
      <tbody>{data.items.map(d => { const e = edits[d.id] ?? {status: d.status, note: ''};
        return <tr key={d.id}><td>{d.supplier}</td><td className="num">₹{d.amount}</td><td>{d.reference}</td><td>{d.received_on}</td>
          <td><select aria-label={`Status of ${d.supplier}'s deposit`} value={e.status} onChange={x => setEdits({...edits, [d.id]: {...e, status: x.target.value as Deposit['status']}})}>
            {Object.entries(DEPOSIT_STATUS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
            {e.status !== d.status && <input aria-label="Note for the change" placeholder="Note (required)" value={e.note} onChange={x => setEdits({...edits, [d.id]: {...e, note: x.target.value}})}/>}
            {d.note && <small className="muted" style={{display: 'block'}}>{d.note}</small>}</td>
          <td>{e.status !== d.status && <button type="button" className="button-secondary button-sm" disabled={busy || e.note.trim().length < 5}
            onClick={() => act(() => api.request<Deposits>(`/bidnet/deposits/${d.id}`, 'POST', {version: d.version, status: e.status, note: e.note}))}>Save</button>}</td></tr>; })}</tbody></table></div>}
    {data.terms && <div className="bn-form">
      <label>Supplier<select value={form.supplier_id} onChange={e => setForm({...form, supplier_id: e.target.value})}><option value="">Choose…</option>
        {data.suppliers.filter(s => !paid.has(s.id)).map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
      <label>Amount (₹)<input type="number" min={0} step="0.01" value={form.amount} onChange={e => setForm({...form, amount: e.target.value})} placeholder={data.terms.amount}/></label>
      <label>Payment reference (UTR, DD…)<input value={form.reference} onChange={e => setForm({...form, reference: e.target.value})}/></label>
      <label>Received on<input type="date" value={form.received_on} onChange={e => setForm({...form, received_on: e.target.value})}/></label>
      <label className="is-wide">Note<input value={form.note} onChange={e => setForm({...form, note: e.target.value})}/></label>
      <div><button type="button" className="button-primary" disabled={busy || !form.supplier_id || !form.amount || form.reference.trim().length < 3 || !form.received_on}
        onClick={() => act(() => api.request<Deposits>(`/bidnet/auctions/${auctionId}/deposits`, 'POST', form))}>Record deposit</button></div></div>}
  </section>;
}
