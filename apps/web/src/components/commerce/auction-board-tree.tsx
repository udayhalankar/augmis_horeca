"use client";
/* Grouped (drill-down) view of the public auction board: Week › Day › Category › auction card.
   Self-contained so it can be removed: delete this file + auction-board-tree.css and set the board back to the flat list. */
import {useEffect, useMemo, useState} from "react";
import {CalendarDays, CalendarRange, ChevronRight, ChevronsDownUp, ChevronsUpDown, Layers, Tag} from "lucide-react";
import {formatMoney} from "@/lib/format";
import {BoardCard, group, type Listing} from "./auction-board";
import "./auction-board-tree.css";

type Level = "week" | "day" | "category";
export type GroupMode = "week-day-category" | "day-category" | "category-day" | "list";
export const GROUP_MODES: {value: GroupMode; label: string; levels: Level[]}[] = [
  {value: "week-day-category", label: "Week › Day › Category", levels: ["week", "day", "category"]},
  {value: "day-category", label: "Day › Category", levels: ["day", "category"]},
  {value: "category-day", label: "Category › Day", levels: ["category", "day"]},
  {value: "list", label: "Flat list", levels: []},
];
const STORE = "auction-board-group";
const DEFAULT_MODE: GroupMode = "week-day-category";

export function useGroupMode(): [GroupMode, (mode: GroupMode) => void] {
  const [mode, setMode] = useState<GroupMode>(DEFAULT_MODE);
  useEffect(() => {
    let saved: string | null = null;
    try { saved = localStorage.getItem(STORE); } catch {}
    if (saved && GROUP_MODES.some(m => m.value === saved)) { const value = saved as GroupMode; queueMicrotask(() => setMode(value)); }
  }, []);
  return [mode, next => { setMode(next); try { localStorage.setItem(STORE, next); } catch {} }];
}

export function BoardToolbar({mode, onMode, onExpand}: {mode: GroupMode; onMode: (m: GroupMode) => void; onExpand: (v: {open: boolean; at: number}) => void}) {
  return <div className="board-toolbar">
    <label><Layers aria-hidden="true"/><span style={{whiteSpace: "nowrap"}}>Group by</span>
      <select value={mode} onChange={e => onMode(e.target.value as GroupMode)}>{GROUP_MODES.map(m => <option key={m.value} value={m.value}>{m.label}</option>)}</select>
    </label>
    {mode !== "list" && <div className="board-toolbar-actions">
      <button type="button" onClick={() => onExpand({open: true, at: Date.now()})}><ChevronsUpDown aria-hidden="true"/>Expand all</button>
      <button type="button" onClick={() => onExpand({open: false, at: Date.now()})}><ChevronsDownUp aria-hidden="true"/>Collapse all</button>
    </div>}
  </div>;
}

const pad = (n: number) => String(n).padStart(2, "0");
const dayKey = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const fmt = (d: Date, opts: Intl.DateTimeFormatOptions) => d.toLocaleDateString("en-IN", opts);
function monday(d: Date) { const m = new Date(d.getFullYear(), d.getMonth(), d.getDate()); m.setDate(m.getDate() - ((m.getDay() + 6) % 7)); return m; }

function keyOf(listing: Listing, level: Level): {key: string; label: string; hint?: string} {
  if (level === "category") return {key: listing.category, label: listing.category};
  const d = new Date(listing.opens_at);
  if (level === "day") {
    const today = new Date(), diff = Math.round((new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime() - new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime()) / 86400000);
    return {key: dayKey(d), label: fmt(d, {weekday: "short", day: "2-digit", month: "short", year: "numeric"}), hint: diff === 0 ? "Today" : diff === 1 ? "Tomorrow" : diff === -1 ? "Yesterday" : undefined};
  }
  const start = monday(d), end = new Date(start); end.setDate(end.getDate() + 6);
  const thisWeek = dayKey(monday(new Date())) === dayKey(start);
  return {key: dayKey(start), label: `${fmt(start, {day: "2-digit", month: "short"})} – ${fmt(end, {day: "2-digit", month: "short", year: "numeric"})}`, hint: thisWeek ? "This week" : undefined};
}

const ICON = {week: CalendarRange, day: CalendarDays, category: Tag};
const NAME = {week: "Week", day: "Day", category: "Category"};

function summary(items: Listing[]) {
  let live = 0, upcoming = 0, closed = 0, value = 0;
  for (const i of items) {
    const g = group(i); if (g === "live") live++; else if (g === "upcoming") upcoming++; else closed++;
    for (const lot of i.lots) value += Number(lot.starting_price) || 0;
  }
  return {live, upcoming, closed, value};
}

export function AuctionBoardTree({items, mode, now, expandAll}: {items: Listing[]; mode: GroupMode; now: number; expandAll: {open: boolean; at: number} | null}) {
  const levels = GROUP_MODES.find(m => m.value === mode)?.levels || [];
  const [open, setOpen] = useState<Record<string, boolean>>({});
  useEffect(() => { if (expandAll) queueMicrotask(() => setOpen({})); }, [expandAll]);
  const toggle = (id: string, current: boolean) => setOpen(o => ({...o, [id]: !current}));
  const isOpen = (id: string, items: Listing[]) => id in open ? open[id] : expandAll ? expandAll.open : items.some(i => group(i) !== "closed");
  return <div className="board-tree" aria-label="Auctions grouped by date and category">
    <Branch items={items} levels={levels} path="" depth={0} now={now} isOpen={isOpen} toggle={toggle}/>
  </div>;
}

function Branch({items, levels, path, depth, now, isOpen, toggle}: {items: Listing[]; levels: Level[]; path: string; depth: number; now: number; isOpen: (id: string, items: Listing[]) => boolean; toggle: (id: string, current: boolean) => void}) {
  const [level, ...rest] = levels;
  const groups = useMemo(() => {
    if (!level) return [];
    const map = new Map<string, {key: string; label: string; hint?: string; items: Listing[]}>();
    for (const l of items) { const k = keyOf(l, level); const g = map.get(k.key) || {...k, items: []}; g.items.push(l); map.set(k.key, g); }
    return [...map.values()].sort((a, b) => a.key.localeCompare(b.key));
  }, [items, level]);
  if (!level) return <div className="board-tree-leaves">{[...items].sort((a, b) => a.opens_at.localeCompare(b.opens_at)).map(l => <BoardCard key={l.code} listing={l} now={now}/>)}</div>;
  const Icon = ICON[level];
  return <>{groups.map(g => {
    const id = `${path}/${level}:${g.key}`, expanded = isOpen(id, g.items), s = summary(g.items);
    return <div key={id} className={`board-node depth-${depth} level-${level}`} data-open={expanded}>
      <button type="button" className="board-node-row" aria-expanded={expanded} onClick={() => toggle(id, expanded)}>
        <ChevronRight className="board-node-chev" aria-hidden="true"/>
        <span className="board-node-icon"><Icon aria-hidden="true"/></span>
        <span className="board-node-name"><small>{NAME[level]}</small>{g.label}{g.hint && <em>{g.hint}</em>}</span>
        <span className="board-node-meta">
          {s.live > 0 && <span className="chip is-live">{s.live} live</span>}
          {s.upcoming > 0 && <span className="chip is-upcoming">{s.upcoming} upcoming</span>}
          {s.closed > 0 && <span className="chip is-closed">{s.closed} closed</span>}
          <span className="board-node-value" title="Total starting value">{formatMoney(s.value)}</span>
          <span className="board-node-count">{g.items.length} auction{g.items.length === 1 ? "" : "s"}</span>
        </span>
      </button>
      {expanded && <div className="board-node-children">
        <Branch items={g.items} levels={rest} path={id} depth={depth + 1} now={now} isOpen={isOpen} toggle={toggle}/>
      </div>}
    </div>;
  })}</>;
}
