import type {ReactNode} from 'react';
import type {LucideIcon} from 'lucide-react';
import {humanize, readable, statusTone, type Tone} from '@/lib/format';

/** Coloured status pill. Tone is inferred from the status value unless given. */
export function StatusBadge({status, tone, children}: {status: unknown; tone?: Tone; children?: ReactNode}) {
  const resolved = tone ?? statusTone(status) ?? 'neutral';
  return <span className={`ui-status tone-${resolved}`}>{children ?? humanize(status)}</span>;
}

/** Object/array data as compact labelled chips — never raw JSON. */
export function KeyValues({value, limit = 8}: {value: unknown; limit?: number}) {
  if (value === null || value === undefined || value === '') return <span className="ui-kv-empty">—</span>;
  if (typeof value !== 'object') return <>{readable(value)}</>;
  const entries = Array.isArray(value) ? value.map((item, index) => [String(index + 1), item] as const)
    : Object.entries(value as Record<string, unknown>).filter(([, item]) => item !== null && item !== undefined && item !== '');
  if (!entries.length) return <span className="ui-kv-empty">—</span>;
  const shown = entries.slice(0, limit);
  return <ul className="ui-kv">{shown.map(([key, item]) => <li key={key}><b>{humanize(key)}</b>{readable(item, 1)}</li>)}{entries.length > limit && <li>+{entries.length - limit} more</li>}</ul>;
}

export type MetricItem = {label: string; value: ReactNode; icon?: LucideIcon; tone?: Tone; hint?: string};

/** A compact row of KPI tiles. */
export function Metrics({items, label = 'Summary'}: {items: MetricItem[]; label?: string}) {
  return <div className="ui-metrics" role="group" aria-label={label}>{items.map(({label: name, value, icon: Icon, tone, hint}) =>
    <div key={name} className={`ui-metric${tone ? ` tone-${tone}` : ''}`} title={hint}>
      {Icon && <span className="ui-metric-icon" aria-hidden="true"><Icon/></span>}
      <div style={{minWidth: 0}}><span>{name}</span><strong>{value}</strong></div>
    </div>)}
  </div>;
}
