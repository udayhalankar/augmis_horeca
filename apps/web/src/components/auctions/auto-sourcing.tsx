'use client';
import {useCallback, useEffect, useState} from 'react';
import Link from 'next/link';
import {CalendarClock, CircleAlert, ExternalLink, Gavel, Hourglass, Send, ShieldCheck, Timer, TrendingDown} from 'lucide-react';
import {api} from '@/lib/api';
import {useSession} from '@/components/session-provider';
import {ErrorMessage} from '@/components/masters/master-workspace';
import {Button, CheckboxField, FormActions, FormSection} from '@/components/ui/form';
import {FormField} from '@/components/ui/form-field';
import {DataTable} from '@/components/ui/data-table';
import {TableHeader} from '@/components/ui/table-header';
import {ReferenceInput} from '@/components/ui/reference-input';
import {Metrics, StatusBadge} from '@/components/ui/display';
import {formatDateTime, formatMoney} from '@/lib/format';
import './auto-sourcing.css';

type Mapping = {product_category_id: string; supplier_category_ids: string[]};
type Settings = Record<string, unknown> & {categories: Mapping[]};
type Policy = {exists: boolean; id?: string; status: string; enabled: boolean; version?: number; settings: Settings; buyer_id?: string; buyer?: string; approved_by?: string | null; approved_at?: string | null; approval_note?: string; edited_by?: string; approval_request_id?: string | null};
type Batch = {id: string; status: string; category: string; warehouse: string; auction_code: string | null; auction_status: string | null; reschedules: number; slot_at: string; total_start: string; lines: number; escalation: string | null; waiting?: string | null};

const NUMBERS: [string, string, string][] = [
  ['start_percent', 'Starting price (% of customer price)', 'pricing'], ['step_percent', 'Bid step (% of starting price)', 'pricing'], ['floor_percent', 'Floor (% of starting price)', 'pricing'],
  ['start_delay_minutes', 'Bidding opens after (minutes)', 'timing'], ['duration_minutes', 'Auction length (minutes)', 'timing'], ['local_head_start_minutes', 'Local supplier head start (minutes)', 'timing'],
  ['reschedule_delay_minutes', 'Next slot after no bids (minutes)', 'timing'], ['max_reschedules', 'Maximum reschedules', 'timing'], ['delivery_days', 'Delivery days after close', 'timing'],
  ['min_auction_value', 'Minimum starting value per auction (INR)', 'limits'], ['min_item_value', 'Minimum starting value per item (INR)', 'limits'], ['minimum_suppliers', 'Minimum qualified suppliers', 'limits'],
  ['max_auction_value', 'Maximum starting value per auction (INR)', 'limits'], ['max_daily_value', 'Maximum value per day (INR)', 'limits'],
  ['marketplace_fee', 'Customer platform fee (INR, incl. GST)', 'marketplace'], ['marketplace_deposit_percent', 'Supplier deposit (% of starting price)', 'marketplace'], ['marketplace_award_days', 'Days for the customer to award', 'marketplace'],
  ['marketplace_gateway_fee_percent', 'Gateway charge deducted from refunds (%)', 'marketplace'], ['marketplace_min_budget', 'Smallest starting price a customer may set (INR)', 'marketplace'],
];

/* Value limits are auction starting values. Show what each figure means for the customer order and the lowest bid allowed. */
const VALUE_KEYS = ['min_auction_value', 'min_item_value', 'max_auction_value', 'max_daily_value'];
function valueHint(settings: Settings, key: string) {
  const value = Number(settings[key]);
  if (!value) return key.startsWith('max') ? 'Blank = no limit.' : 'Blank = no minimum.';
  const start = Number(settings.start_percent) || 70, floor = Number(settings.floor_percent) || 50;
  return `≈ ${formatMoney(value * 100 / start)} of customer orders · bids can fall to ${formatMoney(value * floor / 100)} (floor)`;
}

export function AutoSourcingPanel() {
  const {user} = useSession();
  const can = (code: string) => !!user?.permissions.includes(code);
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [draft, setDraft] = useState<{buyer_id: string; enabled: boolean; settings: Settings} | null>(null);
  const [batches, setBatches] = useState<Batch[]>([]);
  const [slug, setSlug] = useState('');
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let live = true;
    void Promise.all([api.request<Policy>('/auto-sourcing/policy'), api.request<{items: Batch[]}>('/auto-sourcing/batches')]).then(([p, b]) => {
      if (!live) return;
      setPolicy(p); setBatches(b.items);
      setDraft({buyer_id: p.buyer_id || '', enabled: p.enabled, settings: {...p.settings, categories: p.settings.categories?.length ? p.settings.categories : [{product_category_id: '', supplier_category_ids: []}]}});
    }).catch(e => {if (live) setError(e);});
    void api.request<{slug?: string}>('/commerce/admin/settings').then(r => {if (live && r.slug) setSlug(r.slug);}).catch(() => {});
    return () => {live = false;};
  }, [reload]);

  const perform = useCallback(async (work: () => Promise<unknown>, message: string) => {
    setBusy(true); setError(null); setNotice('');
    try {await work(); setNotice(message); setReload(n => n + 1);} catch (e) {setError(e);} finally {setBusy(false);}
  }, []);
  const setSetting = (key: string, value: unknown) => setDraft(d => d && {...d, settings: {...d.settings, [key]: value}});
  const setMapping = (index: number, change: Partial<Mapping>) => setDraft(d => d && {...d, settings: {...d.settings, categories: d.settings.categories.map((m, i) => i === index ? {...m, ...change} : m)}});
  const command = () => crypto.randomUUID();
  const settings = draft?.settings;
  const percent = (key: string) => Number(settings?.[key] ?? 0);
  const example = (price: number) => {const start = price * percent('start_percent') / 100; return {start, step: start * percent('step_percent') / 100, floor: start * percent('floor_percent') / 100};};
  const editable = can('auctions.manage');

  if (!draft || !settings) return <section className="panel"><ErrorMessage error={error}/>{!error && <p className="muted">Loading auto-sourcing policy…</p>}</section>;
  return <div className="auto-sourcing">
    <section className="panel">
      <TableHeader title="Auto-sourcing policy" actions={<>{policy && <StatusBadge status={policy.exists ? policy.status : 'not_configured'}/>}{policy?.enabled && policy.status === 'approved' && <StatusBadge status="active" tone="success">Running</StatusBadge>}{slug && <Link className="button-secondary button-sm" href={`/auction-board/${slug}`} target="_blank"><ExternalLink className="button-icon" aria-hidden="true"/>Public auction board</Link>}</>}/>
      <p className="muted">When a storefront order contains items that are not in stock, the shortfall is grouped by category, a requisition and a reverse auction are created and approved under this policy, and qualified suppliers of that category are invited. Customer identity is never shown to suppliers.</p>
      <Metrics label="How the policy works" items={[
        {label: 'Bidding opens', value: `${settings.start_delay_minutes} min after order`, icon: Timer},
        {label: 'Starting price', value: `${settings.start_percent}% of price`, icon: Gavel, tone: 'info'},
        {label: 'Each bid', value: `${settings.step_percent}% below lowest`, icon: TrendingDown, tone: 'violet'},
        {label: 'No bids', value: `Retry up to ${settings.max_reschedules}×`, icon: CalendarClock, tone: 'warning'},
      ]}/>
      <div className="auto-sourcing-example" aria-label="Worked example">{[100, 85, 65].map(price => {const e = example(price); return <div key={price}><span>Customer pays {formatMoney(price)}</span><strong>Starts at {formatMoney(e.start)}</strong><small>Step {formatMoney(e.step)} · floor {formatMoney(e.floor)}</small></div>;})}</div>
      <ErrorMessage error={error}/>{notice && <p role="status" className="success-notice">{notice}</p>}
      <ol className="auto-sourcing-steps" aria-label="Approval workflow">{[['draft','Save the policy'],['pending_approval','Submit for approval'],['approved','Independent approval in Approvals'],['running','Automation runs']].map(([key,label],index)=>{const order=['draft','pending_approval','approved','running'];const at=policy?.status==='approved'&&policy.enabled?3:Math.max(0,order.indexOf(policy?.status==='rejected'?'draft':policy?.status||'draft'));return <li key={key} className={index<at?'is-done':index===at?'is-current':''}><span>{index+1}</span>{label}</li>;})}</ol>
      {(!policy?.exists || policy.status === 'draft') && <p className="auto-sourcing-state is-draft"><CircleAlert aria-hidden="true"/><span><strong>Draft.</strong> Save your changes, then submit the policy. It is routed to an independent approver in the Approvals inbox; the approver must not be you or the named buyer.</span></p>}
      {policy?.status === 'pending_approval' && <p className="auto-sourcing-state is-pending"><Hourglass aria-hidden="true"/><span><strong>Awaiting approval.</strong> Submitted by {policy.edited_by}. The approver reviews it from the Approvals inbox. Editing is locked until it is decided or withdrawn.</span>{policy.approval_request_id && <Link className="button-secondary button-sm" href={`/approvals?request=${policy.approval_request_id}`}>View in Approvals</Link>}</p>}
      {policy?.status === 'rejected' && <p className="auto-sourcing-state is-rejected"><CircleAlert aria-hidden="true"/><span><strong>Rejected.</strong> Reason: {policy.approval_note}. Update the policy, save and submit it again.</span></p>}
      {policy?.exists && policy.status === 'approved' && <p className="auto-sourcing-approval"><ShieldCheck aria-hidden="true"/><span>Approved by <strong>{policy.approved_by}</strong> on {formatDateTime(policy.approved_at)}{policy.approval_note ? `: ${policy.approval_note}` : ''}. Saving any change returns the policy to draft for a fresh approval.</span></p>}
      {policy?.status === 'suspended' && <p className="auto-sourcing-state is-rejected"><CircleAlert aria-hidden="true"/><span><strong>Suspended.</strong> Automation is stopped. Save and submit the policy again to resume.</span></p>}
      <form onSubmit={event => {event.preventDefault(); void perform(() => api.request('/auto-sourcing/policy', 'PUT', {command_id: command(), version: policy?.version, buyer_id: draft.buyer_id, enabled: draft.enabled, settings: draft.settings}), 'Policy saved. An independent manager must approve it before automation starts.');}}>
        <fieldset disabled={!editable || busy || policy?.status === 'pending_approval'} className="auto-sourcing-fields">
          <div className="form-grid">
            <FormField label="Buyer who prepares requisitions and auctions" required><ReferenceInput label="Buyer" resource="users" value={draft.buyer_id || null} onChange={v => setDraft({...draft, buyer_id: v ? String(v) : ''})} required/></FormField>
            <FormField label="Payment terms offered" required><ReferenceInput label="Payment terms" resource="payment-terms" value={(settings.payment_term_id as string) || null} onChange={v => setSetting('payment_term_id', v ? String(v) : null)} required/></FormField>
            <CheckboxField label="Enable automation once approved" checked={draft.enabled} onChange={e => setDraft({...draft, enabled: e.target.checked})}/>
          </div>
          {(['pricing', 'timing', 'limits', 'marketplace'] as const).map(group => <FormSection key={group} title={group === 'pricing' ? 'Pricing rules' : group === 'timing' ? 'Timing' : group === 'limits' ? 'Limits' : 'Customer-created auctions'}>
            {group === 'marketplace' && <div className="auto-sourcing-hint"><CheckboxField label="Let storefront customers create their own reverse auctions" checked={!!settings.marketplace_enabled} onChange={e => setSetting('marketplace_enabled', e.target.checked)}/><p className="muted">The customer pays the platform fee to publish. Each supplier pays the deposit before bidding; losers are refunded less the gateway charge, the winner&apos;s deposit is held as security. Suppliers come from the category mapping below. The customer buys directly from the winner.</p></div>}
            {group === 'limits' && <p className="muted auto-sourcing-hint">Values are auction starting values (after the starting-price %). Storefront demand keeps collecting per category. An item joins an auction only once its value reaches the per-item minimum, and the auction launches only once those items together reach the per-auction minimum. Items still below the minimum carry over to the next auction. Leave blank for no minimum.</p>}
            {NUMBERS.filter(([, , g]) => g === group).map(([key, label]) => {
              const field = <FormField key={key} label={label}><input type="number" min={0} step="any" value={settings[key] === null || settings[key] === undefined ? '' : String(settings[key])} onChange={e => setSetting(key, e.target.value === '' ? null : Number(e.target.value))}/></FormField>;
              return VALUE_KEYS.includes(key) ? <div key={key} className="auto-sourcing-auto">{field}<small>{valueHint(settings, key)}</small></div> : field;
            })}
          </FormSection>)}
          <FormSection title="Categories and qualified suppliers">
            <p className="muted">Only mapped product categories are auto-sourced. Approved suppliers in the selected supplier categories are invited and qualified automatically.</p>
            {settings.categories.map((row, index) => <div className="auto-sourcing-map" key={index}>
              <FormField label="Product category"><ReferenceInput label={`Product category ${index + 1}`} resource="product-categories" value={row.product_category_id || null} onChange={v => setMapping(index, {product_category_id: v ? String(v) : ''})}/></FormField>
              <FormField label="Supplier categories allowed to bid"><ReferenceInput label={`Supplier categories ${index + 1}`} resource="supplier-categories" multiple value={row.supplier_category_ids} onChange={v => setMapping(index, {supplier_category_ids: Array.isArray(v) ? v.map(String) : []})}/></FormField>
              <Button variant="text" className="danger" onClick={() => setDraft({...draft, settings: {...settings, categories: settings.categories.filter((_, i) => i !== index)}})}>Remove</Button>
            </div>)}
            <Button variant="secondary" size="sm" onClick={() => setDraft({...draft, settings: {...settings, categories: [...settings.categories, {product_category_id: '', supplier_category_ids: []}]}})}>Add category mapping</Button>
          </FormSection>
          {editable && policy?.status !== 'pending_approval' && <FormActions><Button type="submit" disabled={busy}>{policy?.status === 'approved' ? 'Save changes (needs re-approval)' : 'Save policy'}</Button></FormActions>}
        </fieldset>
      </form>
      {policy?.exists && editable && <div className="auto-sourcing-actions">
        {['draft', 'rejected'].includes(policy.status) && <Button disabled={busy} icon={Send} onClick={() => void perform(() => api.request('/auto-sourcing/policy/submit', 'POST', {command_id: command(), version: policy.version}), 'Submitted. The policy is now in the Approvals inbox of the eligible approvers.')}>Submit for approval</Button>}
        {policy.status === 'pending_approval' && <Button variant="secondary" disabled={busy} onClick={() => void perform(() => api.request('/auto-sourcing/policy/withdraw', 'POST', {command_id: command(), version: policy.version}), 'Withdrawn. The policy is back in draft.')}>Withdraw submission</Button>}
        {policy.status === 'approved' && <Button variant="secondary" disabled={busy} onClick={() => void perform(() => api.request('/auto-sourcing/policy/suspend', 'POST', {command_id: command(), version: policy.version, note: 'Suspended'}), 'Automation suspended.')}>Suspend automation</Button>}
        {policy.status === 'approved' && policy.enabled && <Button variant="secondary" disabled={busy} onClick={() => void perform(() => api.request('/auto-sourcing/run', 'POST', {command_id: command()}), 'Automation ran. New shortfalls were sourced.')}>Run now</Button>}
      </div>}
    </section>
    <section className="panel table-panel">
      <TableHeader title="Auto-sourced batches"/>
      <DataTable label="Auto-sourced batches"><thead><tr><th>Category</th><th>Warehouse</th><th>Auction</th><th>Status</th><th>Opens</th><th>Starting value</th><th>Order lines</th><th>Reschedules</th><th>Notes</th></tr></thead>
        <tbody>{batches.map(b => <tr key={b.id}><td>{b.category}</td><td>{b.warehouse}</td><td>{b.auction_code || '—'}</td><td>{b.status}</td><td>{formatDateTime(b.slot_at)}</td><td>{formatMoney(b.total_start)}</td><td>{b.lines}</td><td>{b.reschedules}</td><td>{b.escalation || b.waiting || '—'}</td></tr>)}</tbody>
      </DataTable>
      {!batches.length && <p className="ui-empty-state">No storefront shortfalls have been auto-sourced yet.</p>}
    </section>
  </div>;
}
