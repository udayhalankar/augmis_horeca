"use client";
/* Dashboard charts: hand-built SVG, one consistent system.
   - Categorical colours in fixed order (blue, orange, aqua), validated for colour-vision deficiency on the card surface.
   - Thin marks, 4px rounded bar ends on the baseline, 2px gaps, recessive grid, one y-axis.
   - Every chart has a hover/focus tooltip, a legend when it has 2+ series, and a table view. */
import {useEffect, useId, useMemo, useRef, useState, type ReactNode} from "react";
import {Table2} from "lucide-react";
import "./charts.css";

export type Series = {key: string; name: string};
const SLOTS = ["var(--viz-1)", "var(--viz-2)", "var(--viz-3)"];
export const seriesColor = (i: number) => SLOTS[i % SLOTS.length];

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null); const [width, setWidth] = useState(0);
  useEffect(() => {
    const el = ref.current; if (!el) return;
    const ro = new ResizeObserver(([e]) => setWidth(Math.floor(e.contentRect.width)));
    ro.observe(el); return () => ro.disconnect();
  }, []);
  return [ref, width] as const;
}

/** Round axis maximum and 4-5 ticks. */
function niceTicks(max: number) {
  if (max <= 0) return {top: 1, ticks: [0, 1]};
  const raw = max / 4, mag = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 2.5, 5, 10].map(m => m * mag).find(s => s >= raw) || raw;
  const top = Math.ceil(max / step) * step;
  return {top, ticks: Array.from({length: Math.round(top / step) + 1}, (_, i) => i * step)};
}

export const compact = (n: number) => new Intl.NumberFormat("en-IN", {notation: "compact", maximumFractionDigits: 1}).format(n);

export function ChartCard({title, subtitle, children, table, action, wide, half}: {title: string; subtitle?: string; children: ReactNode; table?: {headings: string[]; rows: (string | number)[][]}; action?: ReactNode; wide?: boolean; half?: boolean}) {
  const [showTable, setShowTable] = useState(false);
  return <section className={`viz-card${wide ? " is-wide" : half ? " is-half" : ""}`} aria-label={title}>
    <header><div><h3>{title}</h3>{subtitle && <p>{subtitle}</p>}</div>
      <div className="viz-head-actions">{action}{table && <button type="button" className="viz-table-toggle" aria-pressed={showTable} onClick={() => setShowTable(!showTable)}><Table2 aria-hidden="true"/>{showTable ? "Chart" : "Table"}</button>}</div></header>
    {showTable && table ? <div className="viz-table-wrap"><table className="viz-table"><thead><tr>{table.headings.map((h, i) => <th key={h} className={i ? "is-num" : ""}>{h}</th>)}</tr></thead>
      <tbody>{table.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className={j ? "is-num" : ""}>{c}</td>)}</tr>)}</tbody></table></div> : children}
  </section>;
}

export function Legend({series}: {series: {name: string; color: string; kind?: "rect" | "line"}[]}) {
  if (series.length < 2) return null;
  return <ul className="viz-legend">{series.map(s => <li key={s.name}><i className={s.kind === "line" ? "is-line" : ""} style={{background: s.color}}/>{s.name}</li>)}</ul>;
}

type Tip = {x: number; y: number; title: string; rows: {name: string; value: string; color: string}[]} | null;
function Tooltip({tip}: {tip: Tip}) {
  if (!tip) return null;
  return <div className="viz-tip" role="status" style={{left: tip.x, top: tip.y}}><strong>{tip.title}</strong>{tip.rows.map(r => <span key={r.name}><i style={{background: r.color}}/>{r.name}<b>{r.value}</b></span>)}</div>;
}

/** Vertical columns: one series, or up to three grouped series per category (e.g. weeks). */
export function ColumnChart({data, series, format = compact, height = 220, label}: {data: {label: string; full?: string; values: number[]}[]; series: Series[]; format?: (n: number) => string; height?: number; label: string}) {
  const [ref, width] = useWidth<HTMLDivElement>(); const [tip, setTip] = useState<Tip>(null); const [hover, setHover] = useState(-1);
  const left = 44, right = 8, top = 10, bottom = 26;
  const max = Math.max(0, ...data.flatMap(d => d.values));
  const {top: yTop, ticks} = niceTicks(max);
  const plotW = Math.max(0, width - left - right), plotH = height - top - bottom;
  const band = data.length ? plotW / data.length : 0;
  const groupW = Math.min(band * 0.7, 18 * series.length + 2 * (series.length - 1));
  const barW = series.length ? Math.max(2, (groupW - 2 * (series.length - 1)) / series.length) : 0;
  const y = (v: number) => top + plotH - (v / yTop) * plotH;
  const every = Math.max(1, Math.ceil(data.length / Math.max(1, Math.floor(plotW / 56))));
  const show = (i: number, el: Element) => {
    const host = ref.current!.getBoundingClientRect(), r = el.getBoundingClientRect();
    setHover(i); setTip({x: r.left - host.left + r.width / 2, y: r.top - host.top, title: data[i].full || data[i].label, rows: series.map((s, k) => ({name: s.name, value: format(data[i].values[k] || 0), color: seriesColor(k)}))});
  };
  return <div className="viz-plot" ref={ref} style={{height}} onPointerLeave={() => { setTip(null); setHover(-1); }}>
    {width > 0 && <svg width={width} height={height} role="img" aria-label={label}>
      {ticks.map(t => <g key={t}><line className="viz-grid" x1={left} x2={width - right} y1={y(t)} y2={y(t)}/><text className="viz-axis" x={left - 6} y={y(t)} dy="0.32em" textAnchor="end">{format(t)}</text></g>)}
      {data.map((d, i) => { const x0 = left + band * i + (band - groupW) / 2; return <g key={i} className={`viz-group${hover === i ? " is-hover" : ""}`} tabIndex={0} aria-label={`${d.full || d.label}: ${series.map((s, k) => `${s.name} ${format(d.values[k] || 0)}`).join(", ")}`}
        onPointerEnter={e => show(i, e.currentTarget)} onFocus={e => show(i, e.currentTarget)} onBlur={() => { setTip(null); setHover(-1); }}>
        <rect className="viz-hit" x={left + band * i} y={top} width={band} height={plotH}/>
        {series.map((s, k) => { const v = d.values[k] || 0, h = Math.max(0, y(0) - y(v)); return h > 0 ? <path key={s.key} fill={seriesColor(k)} d={roundedTop(x0 + k * (barW + 2), y(v), barW, h, Math.min(4, barW / 2, h))}/> : null; })}
        {i % every === 0 && <text className="viz-axis" x={left + band * i + band / 2} y={height - 8} textAnchor="middle">{d.label}</text>}
      </g>; })}
      <line className="viz-baseline" x1={left} x2={width - right} y1={y(0)} y2={y(0)}/>
    </svg>}
    <Tooltip tip={tip}/>
  </div>;
}

function roundedTop(x: number, y: number, w: number, h: number, r: number) {
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
}

/** One series over time: 2px line, soft area, crosshair + tooltip snapping to the nearest point. */
export function LineChart({data, name, format = compact, height = 220, label}: {data: {label: string; full?: string; value: number}[]; name: string; format?: (n: number) => string; height?: number; label: string}) {
  const [ref, width] = useWidth<HTMLDivElement>(); const [at, setAt] = useState(-1);
  const gid = useId().replace(/:/g, "");
  const left = 52, right = 12, top = 12, bottom = 26;
  const {top: yTop, ticks} = niceTicks(Math.max(0, ...data.map(d => d.value)));
  const plotW = Math.max(0, width - left - right), plotH = height - top - bottom;
  const x = (i: number) => left + (data.length > 1 ? (plotW * i) / (data.length - 1) : plotW / 2);
  const y = (v: number) => top + plotH - (v / yTop) * plotH;
  const path = data.map((d, i) => `${i ? "L" : "M"}${x(i)},${y(d.value)}`).join("");
  const every = Math.max(1, Math.ceil(data.length / Math.max(1, Math.floor(plotW / 56))));
  const move = (clientX: number) => { const host = ref.current!.getBoundingClientRect(); const rel = clientX - host.left; let best = 0; data.forEach((_, i) => { if (Math.abs(x(i) - rel) < Math.abs(x(best) - rel)) best = i; }); setAt(best); };
  const point = at >= 0 ? data[at] : null;
  return <div className="viz-plot" ref={ref} style={{height}} tabIndex={0} aria-label={`${label}. Use left and right arrow keys to read values.`}
    onPointerMove={e => move(e.clientX)} onPointerLeave={() => setAt(-1)} onBlur={() => setAt(-1)}
    onKeyDown={e => { if (e.key === "ArrowRight") setAt(Math.min(data.length - 1, at + 1)); if (e.key === "ArrowLeft") setAt(Math.max(0, at < 0 ? data.length - 1 : at - 1)); }}>
    {width > 0 && <svg width={width} height={height} role="img" aria-label={label}>
      <defs><linearGradient id={gid} x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="var(--viz-1)" stopOpacity="0.18"/><stop offset="1" stopColor="var(--viz-1)" stopOpacity="0"/></linearGradient></defs>
      {ticks.map(t => <g key={t}><line className="viz-grid" x1={left} x2={width - right} y1={y(t)} y2={y(t)}/><text className="viz-axis" x={left - 6} y={y(t)} dy="0.32em" textAnchor="end">{format(t)}</text></g>)}
      {data.length > 0 && <path d={`${path}L${x(data.length - 1)},${y(0)}L${x(0)},${y(0)}Z`} fill={`url(#${gid})`}/>}
      <path d={path} fill="none" stroke="var(--viz-1)" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round"/>
      {data.map((d, i) => i % every === 0 && <text key={i} className="viz-axis" x={x(i)} y={height - 8} textAnchor="middle">{d.label}</text>)}
      <line className="viz-baseline" x1={left} x2={width - right} y1={y(0)} y2={y(0)}/>
      {point && <><line className="viz-crosshair" x1={x(at)} x2={x(at)} y1={top} y2={y(0)}/><circle cx={x(at)} cy={y(point.value)} r={4.5} fill="var(--viz-1)" stroke="var(--viz-surface)" strokeWidth={2}/></>}
      {data.length > 0 && <circle cx={x(data.length - 1)} cy={y(data[data.length - 1].value)} r={3.5} fill="var(--viz-1)"/>}
    </svg>}
    {point && <Tooltip tip={{x: x(at), y: y(point.value), title: point.full || point.label, rows: [{name, value: format(point.value), color: "var(--viz-1)"}]}}/>}
  </div>;
}

/** Ranked horizontal bars (categories, suppliers): sorted, value labels on every bar. */
export function BarList({items, format = (n: number) => n.toLocaleString("en-IN"), empty = "No data yet.", color = "var(--viz-1)", limit = 8}: {items: {label: string; value: number}[]; format?: (n: number) => string; empty?: string; color?: string; limit?: number}) {
  const sorted = useMemo(() => [...items].filter(i => i.value > 0).sort((a, b) => b.value - a.value), [items]);
  const max = Math.max(1, ...sorted.map(i => i.value));
  if (!sorted.length) return <p className="viz-empty">{empty}</p>;
  const rest = sorted.length - limit;
  return <><ul className="viz-barlist">{sorted.slice(0, limit).map(i => <li key={i.label} tabIndex={0} title={`${i.label}: ${format(i.value)}`}>
    <span className="viz-bl-label">{i.label}</span><span className="viz-bl-track"><span style={{width: `${(i.value / max) * 100}%`, background: color}}/></span><b>{format(i.value)}</b></li>)}</ul>{rest > 0 && <p className="viz-more">and {rest} more · use Table for the full list</p>}</>;
}

/** Part-to-whole for a few states: one segmented bar with a legend that carries the numbers. */
export function SegmentBar({parts, format = (n: number) => n.toLocaleString("en-IN"), empty = "Nothing to show yet."}: {parts: {label: string; value: number; color: string}[]; format?: (n: number) => string; empty?: string}) {
  const total = parts.reduce((s, p) => s + p.value, 0);
  if (!total) return <p className="viz-empty">{empty}</p>;
  return <div className="viz-segment">
    <div className="viz-seg-bar" role="img" aria-label={parts.map(p => `${p.label} ${format(p.value)}`).join(", ")}>{parts.filter(p => p.value > 0).map(p => <span key={p.label} title={`${p.label}: ${format(p.value)} (${Math.round(p.value / total * 100)}%)`} style={{flexGrow: p.value, background: p.color}}/>)}</div>
    <ul className="viz-seg-legend">{parts.map(p => <li key={p.label}><i style={{background: p.color}}/><span>{p.label}</span><b>{format(p.value)}</b><small>{Math.round(p.value / total * 100)}%</small></li>)}</ul>
  </div>;
}

export function StatTile({label, value, delta, hint, tone}: {label: string; value: string; delta?: {text: string; good: boolean} | null; hint?: string; tone?: "warn" | "bad"}) {
  return <div className={`viz-stat${tone ? ` is-${tone}` : ""}`}><span>{label}</span><strong>{value}</strong>{delta && <em className={delta.good ? "is-up" : "is-down"}>{delta.good ? "▲" : "▼"} {delta.text}</em>}{hint && <small>{hint}</small>}</div>;
}
