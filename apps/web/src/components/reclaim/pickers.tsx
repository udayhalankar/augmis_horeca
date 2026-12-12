"use client";
/* RECLAIM's own pickers, made for phones: a row of cards with left/right arrows, a month calendar, time slots, and a service chooser. */
import {useCallback, useEffect, useMemo, useRef, useState, type ReactNode} from "react";
import {CalendarDays, Check, ChevronDown, ChevronLeft, ChevronRight, Search, X} from "lucide-react";
import {GROUP, IconTile, serviceIcon, tone} from "./look";
import type {Service} from "./portal";

/** Cards side by side; arrows move one screenful. Swiping works too. */
export function Carousel({label, children}: {label: string; children: ReactNode}) {
  const track = useRef<HTMLDivElement>(null); const [edge, setEdge] = useState({start: true, end: true});
  const update = useCallback(() => { const t = track.current; if (t) setEdge({start: t.scrollLeft <= 4, end: t.scrollLeft + t.clientWidth >= t.scrollWidth - 4}); }, []);
  useEffect(() => { const t = track.current; if (!t) return; const watch = new ResizeObserver(update); watch.observe(t); return () => watch.disconnect(); }, [update]);
  const move = (dir: number) => { const t = track.current; if (t) t.scrollBy({left: dir * t.clientWidth * 0.95, behavior: "smooth"}); };
  const fits = edge.start && edge.end;
  return <div className={`rcl-carousel${fits ? " is-fit" : ""}`}>
    <button type="button" className="rcl-arrow" aria-label={`Previous ${label}`} disabled={edge.start} onClick={() => move(-1)}><ChevronLeft aria-hidden="true"/></button>
    <div ref={track} className="rcl-track" onScroll={update}>{children}</div>
    <button type="button" className="rcl-arrow" aria-label={`More ${label}`} disabled={edge.end} onClick={() => move(1)}><ChevronRight aria-hidden="true"/></button></div>;
}

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const parse = (x: string) => { const [y, m, d] = x.split("-").map(Number); return new Date(y, m - 1, d); };
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** A month calendar with round day buttons. value and min/max are YYYY-MM-DD; empty value means none chosen. */
export function DatePicker({label, value, onChange, min, max, emptyLabel}: {label: string; value: string; onChange: (x: string) => void; min?: string; max?: string; emptyLabel?: string}) {
  const start = value ? parse(value) : min ? parse(min) : new Date();
  const [month, setMonth] = useState(() => new Date(start.getFullYear(), start.getMonth(), 1));
  const first = (month.getDay() + 6) % 7;   // Monday first
  const count = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
  const cells = [...Array(first).fill(null), ...Array.from({length: count}, (_, n) => new Date(month.getFullYear(), month.getMonth(), n + 1))];
  const minM = min ? new Date(parse(min).getFullYear(), parse(min).getMonth(), 1) : null; const maxM = max ? new Date(parse(max).getFullYear(), parse(max).getMonth(), 1) : null;
  const shift = (n: number) => setMonth(new Date(month.getFullYear(), month.getMonth() + n, 1));
  const today = iso(new Date());
  return <div className="rcl-calendar" role="group" aria-label={label}>
    <div className="rcl-cal-head">
      <span className="rcl-chip is-dark"><CalendarDays aria-hidden="true"/>{month.toLocaleDateString("en-IN", {month: "long", year: "numeric"})}</span>
      {emptyLabel && <button type="button" className={`rcl-chip${value ? "" : " is-dark"}`} aria-pressed={!value} onClick={() => onChange("")}>{!value && <Check aria-hidden="true"/>}{emptyLabel}</button>}
      <span className="rcl-cal-nav"><button type="button" aria-label="Previous month" disabled={!!minM && month <= minM} onClick={() => shift(-1)}><ChevronLeft aria-hidden="true"/></button>
        <button type="button" aria-label="Next month" disabled={!!maxM && month >= maxM} onClick={() => shift(1)}><ChevronRight aria-hidden="true"/></button></span></div>
    <div className="rcl-cal-grid">{DAYS.map(d => <span key={d} className="rcl-cal-day" aria-hidden="true">{d}</span>)}
      {cells.map((d, n) => { if (!d) return <span key={`gap-${n}`}/>; const key = iso(d); const off = (!!min && key < min) || (!!max && key > max);
        return <button key={key} type="button" disabled={off} aria-pressed={key === value} aria-label={d.toLocaleDateString("en-IN", {weekday: "long", day: "numeric", month: "long", year: "numeric"})}
          className={`rcl-cal-date${key === value ? " is-on" : ""}${key === today ? " is-today" : ""}`} onClick={() => onChange(key)}>{d.getDate()}</button>; })}</div>
    <p className="rcl-cal-picked" aria-live="polite">{value ? parse(value).toLocaleDateString("en-IN", {weekday: "long", day: "numeric", month: "long", year: "numeric"}) : emptyLabel || "Choose a date"}</p></div>;
}

/** Half-hour slots as chips, scrolled sideways. value is HH:MM. */
export function TimeSlots({label, value, onChange, from = 6, to = 22}: {label: string; value: string; onChange: (x: string) => void; from?: number; to?: number}) {
  const slots = useMemo(() => Array.from({length: (to - from) * 2}, (_, n) => `${String(from + Math.floor(n / 2)).padStart(2, "0")}:${n % 2 ? "30" : "00"}`), [from, to]);
  const show = (x: string) => { const [h, m] = x.split(":").map(Number); return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "am" : "pm"}`; };
  return <div className="rcl-slots" role="group" aria-label={label}>{slots.map(s => <button key={s} type="button" aria-pressed={s === value} className={`rcl-chip${s === value ? " is-dark" : ""}`} onClick={() => onChange(s)}>{show(s)}</button>)}</div>;
}

/** The service, chosen from a sheet that lists every group with its icons, with a search box. */
export function ServicePicker({services, categories, value, onChange}: {services: Service[]; categories: Record<string, string>; value: string; onChange: (id: string) => void}) {
  const [open, setOpen] = useState(false); const [q, setQ] = useState(""); const opener = useRef<HTMLButtonElement>(null); const search = useRef<HTMLInputElement>(null);
  const chosen = services.find(s => s.id === value);
  useEffect(() => {
    if (!open) return; if (window.matchMedia("(pointer: fine)").matches) search.current?.focus(); document.body.style.overflow = "hidden";   // phones: no keyboard popping up over the list
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    const back = opener.current;   // focus returns to the button when the sheet closes
    window.addEventListener("keydown", key); return () => { window.removeEventListener("keydown", key); document.body.style.overflow = ""; back?.focus(); };
  }, [open]);
  const needle = q.trim().toLowerCase();
  const groups = Object.entries(categories).map(([key, label]) => [key, label, services.filter(s => s.category === key && (!needle || `${s.name} ${s.description} ${label}`.toLowerCase().includes(needle)))] as const)
    .filter(([, , list]) => list.length);
  const pick = (id: string) => { onChange(id); setOpen(false); setQ(""); };
  return <div className="rcl-picker"><span className="rcl-picker-label" id="service-label">Service</span>
    <button ref={opener} type="button" className={`rcl-picker-button${chosen ? " is-chosen" : ""}`} aria-labelledby="service-label service-value" aria-haspopup="dialog" onClick={() => setOpen(true)}>
      {chosen ? <IconTile icon={serviceIcon(chosen.code, chosen.category)} tone={tone(chosen.category)} size="sm"/> : null}
      <span id="service-value">{chosen ? <><strong>{chosen.name}</strong><small>{categories[chosen.category]}</small></> : "Choose a service"}</span><ChevronDown aria-hidden="true"/></button>
    {open && <div className="rcl-sheet-backdrop" onClick={() => setOpen(false)}>
      <div className="rcl-sheet" role="dialog" aria-modal="true" aria-label="Choose a service" onClick={e => e.stopPropagation()}>
        <div className="rcl-sheet-head"><h2>Choose a service</h2><button type="button" aria-label="Close" onClick={() => setOpen(false)}><X aria-hidden="true"/></button></div>
        <label className="rcl-sheet-search"><Search aria-hidden="true"/><span className="sr-only">Search services</span><input ref={search} type="search" placeholder="Search, e.g. shraddh, pooja, visit" value={q} onChange={e => setQ(e.target.value)}/></label>
        <div className="rcl-sheet-body">{groups.length ? groups.map(([key, label, list]) => { const g = GROUP[key] || GROUP.other;
          return <section key={key}><h3><IconTile icon={g.icon} tone={g.tone} size="sm"/>{label}</h3>
            <ul>{list.map(s => <li key={s.id}><button type="button" aria-pressed={s.id === value} className={s.id === value ? "is-on" : ""} onClick={() => pick(s.id)}>
              <IconTile icon={serviceIcon(s.code, s.category)} tone={tone(s.category)}/><span><strong>{s.name}</strong><small>{s.description}</small></span>{s.id === value && <Check aria-hidden="true"/>}</button></li>)}</ul></section>; })
          : <p className="muted">No service matches “{q}”.</p>}</div></div></div>}</div>;
}
