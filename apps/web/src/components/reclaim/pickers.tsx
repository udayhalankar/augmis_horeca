"use client";
/* RECLAIM's own pickers, made for phones: a row of cards with left/right arrows, a month calendar, time slots, and a service chooser. */
import {Children, useEffect, useId, useMemo, useRef, useState, type CSSProperties, type MouseEvent, type ReactNode} from "react";
import {ArrowLeft, CalendarDays, Check, ChevronDown, ChevronLeft, ChevronRight, Landmark, Map as MapIcon, MapPin, Search, X} from "lucide-react";
import {api} from "@/lib/api";
import {GROUP, IconTile, serviceIcon, tone} from "./look";
import type {Service} from "./portal";

/** 3 columns, or 2 on a phone. */
function useColumns() {
  const [cols, setCols] = useState(3);
  useEffect(() => { const q = window.matchMedia("(max-width: 760px)"); const set = () => setCols(q.matches ? 2 : 3); set();
    q.addEventListener("change", set); return () => q.removeEventListener("change", set); }, []);
  return cols;
}

/** One group of cards in a single row, equal widths and heights: left/right arrows on the row's edges move it along a page at a time
 *  (so every row keeps the same edges as the Ask card), and More opens a window with every card of the group. */
export function CardRow({title, name, children, className = ""}: {title: ReactNode; name: string; children: ReactNode; className?: string}) {
  const cols = useColumns(); const items = Children.toArray(children);
  const track = useRef<HTMLDivElement>(null); const [ends, setEnds] = useState({left: false, right: false}); const [all, setAll] = useState(false);
  useEffect(() => {
    const t = track.current; if (!t) return;
    const check = () => setEnds({left: t.scrollLeft > 4, right: t.scrollLeft + t.clientWidth < t.scrollWidth - 4});
    check(); t.addEventListener("scroll", check, {passive: true}); const ro = new ResizeObserver(check); ro.observe(t);
    return () => { t.removeEventListener("scroll", check); ro.disconnect(); };
  }, [items.length, cols]);
  const move = (dir: 1 | -1) => { const t = track.current; if (t) t.scrollBy({left: dir * t.clientWidth, behavior: "smooth"}); };
  return <section className={`rcl-row-group ${className}`}>
    <header className="rcl-row-head">{title}{items.length > cols && <button type="button" className="rcl-more" aria-haspopup="dialog" onClick={() => setAll(true)}>
      More ({items.length})<ChevronRight aria-hidden="true"/></button>}</header>
    <div className="rcl-row-frame">
      <div ref={track} className="rcl-cards is-row" style={{"--cols": cols} as CSSProperties} role="group" aria-label={name}>{items}</div>
      {ends.left && <button type="button" className="rcl-row-arrow is-left" aria-label={`Previous ${name}`} onClick={() => move(-1)}><ChevronLeft aria-hidden="true"/></button>}
      {ends.right && <button type="button" className="rcl-row-arrow is-right" aria-label={`Next ${name}`} onClick={() => move(1)}><ChevronRight aria-hidden="true"/></button>}</div>
    {all && <AllCards name={name} cols={cols} onClose={() => setAll(false)}>{items}</AllCards>}</section>;
}

/** Every card of a group in a window. Choosing anything inside it (a link or a button) closes the window. */
function AllCards({name, cols, onClose, children}: {name: string; cols: number; onClose: () => void; children: ReactNode}) {
  return <Modal title={name} onClose={onClose} onClick={e => { if ((e.target as HTMLElement).closest(".rcl-cards a, .rcl-cards button")) onClose(); }}>
    <div className="rcl-cards" style={{"--cols": cols} as CSSProperties}>{children}</div></Modal>;
}

/** A centred window (a sheet from the bottom on a phone) with a title and a close button. Escape closes it; so does a tap outside,
 *  unless keep is set (forms, so a stray tap does not lose what was typed). Focus goes to the first field, and back to where it was after. */
export function Modal({title, onClose, children, keep, onClick}: {title: string; onClose: () => void; children: ReactNode; keep?: boolean; onClick?: (e: MouseEvent<HTMLDivElement>) => void}) {
  const box = useRef<HTMLDivElement>(null); const closeRef = useRef(onClose); useEffect(() => { closeRef.current = onClose; });
  useEffect(() => {
    const back = document.activeElement as HTMLElement | null; document.body.style.overflow = "hidden";
    (box.current?.querySelector<HTMLElement>(".rcl-sheet-body input:not([type=checkbox]), .rcl-sheet-body textarea") || box.current?.querySelector<HTMLElement>(".rcl-sheet-head button"))?.focus();
    const key = (e: KeyboardEvent) => { if (e.key === "Escape" && !box.current?.querySelector(".rcl-sheet-backdrop")) closeRef.current(); };   // a picker open inside closes first
    window.addEventListener("keydown", key); return () => { window.removeEventListener("keydown", key); document.body.style.overflow = ""; back?.focus(); };
  }, []);
  return <div className="rcl-sheet-backdrop" onClick={keep ? undefined : onClose}>
    <div ref={box} className="rcl-sheet is-wide" role="dialog" aria-modal="true" aria-label={title} onClick={e => { e.stopPropagation(); onClick?.(e); }}>
      <div className="rcl-sheet-head"><h2>{title}</h2><button type="button" aria-label="Close" onClick={onClose}><X aria-hidden="true"/></button></div>
      <div className="rcl-sheet-body">{children}</div></div></div>;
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

/** A field that shows its value, and opens in place when tapped (one at a time: the parent says which is open). */
export function Expander({label, value, placeholder, icon, open, onToggle, children}: {label: string; value: string; placeholder: string; icon?: ReactNode; open: boolean; onToggle: () => void; children: ReactNode}) {
  const id = useId();
  return <div className={`rcl-expander${open ? " is-open" : ""}`}><span className="rcl-picker-label" id={`${id}-l`}>{label}</span>
    <button type="button" className={`rcl-picker-button${value ? " is-chosen" : ""}`} aria-expanded={open} aria-controls={`${id}-p`} aria-labelledby={`${id}-l ${id}-v`} onClick={onToggle}>
      <span className="rcl-picker-value">{icon}<strong id={`${id}-v`}>{value || placeholder}</strong></span><ChevronDown aria-hidden="true" className="rcl-expander-arrow"/></button>
    {open && <div className="rcl-expander-body" id={`${id}-p`}>{children}</div>}</div>;
}

const time12 = (x: string) => { const [h, m] = x.split(":").map(Number); return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "am" : "pm"}`; };
/** "Sun, 10 Jan 2027, 9:00 am" */
export const dayTime = (day: string, time: string) => day ? `${parse(day).toLocaleDateString("en-IN", {weekday: "short", day: "numeric", month: "short", year: "numeric"})}${time ? `, ${time12(time)}` : ""}` : "";

/** A day as a row of cards scrolled sideways, then a time as chips; shown when the field is tapped. Closes once both are chosen. */
export function WhenPicker({label, day, time, onChange, min, max, open, onToggle}: {label: string; day: string; time: string; onChange: (day: string, time: string) => void;
  min: string; max: string; open: boolean; onToggle: () => void}) {
  const days = useMemo(() => { const out: string[] = []; for (let d = parse(min); iso(d) <= max; d.setDate(d.getDate() + 1)) out.push(iso(d)); return out; }, [min, max]);
  const strip = useRef<HTMLDivElement>(null);
  useEffect(() => {   // the chosen day in view when it opens
    const el = strip.current; const card = el?.querySelector<HTMLElement>('[aria-pressed="true"]');
    if (el && card) el.scrollLeft = card.offsetLeft - el.offsetLeft - 8;
  }, [open]);
  const today = iso(new Date()); const next = parse(today); next.setDate(next.getDate() + 1); const tomorrow = iso(next);
  const value = day ? dayTime(day, time) + (time ? "" : " · choose a time") : "";
  return <Expander label={label} value={value} placeholder="Choose the day and time" icon={<CalendarDays aria-hidden="true"/>} open={open} onToggle={onToggle}>
    <div className="rcl-days" ref={strip} role="group" aria-label={`Day ${label.toLowerCase()}`}>{days.map(d => { const x = parse(d); return <button key={d} type="button" aria-pressed={d === day}
      className={`rcl-day${d === day ? " is-on" : ""}`} aria-label={x.toLocaleDateString("en-IN", {weekday: "long", day: "numeric", month: "long", year: "numeric"})}
      onClick={() => { onChange(d, time); if (time) onToggle(); }}>
      <small>{d === today ? "Today" : d === tomorrow ? "Tomorrow" : x.toLocaleDateString("en-IN", {weekday: "short"})}</small><strong>{x.getDate()} {x.toLocaleDateString("en-IN", {month: "short"})}</strong></button>; })}</div>
    <p className="rcl-legend">Time</p>
    <TimeSlots label={`Time ${label.toLowerCase()}`} value={time} onChange={t => { onChange(day, t); if (day) onToggle(); }} from={0} to={24}/>
  </Expander>;
}

/** Half-hour slots as chips, scrolled sideways. value is HH:MM. */
export function TimeSlots({label, value, onChange, from = 6, to = 22}: {label: string; value: string; onChange: (x: string) => void; from?: number; to?: number}) {
  const slots = useMemo(() => Array.from({length: (to - from) * 2}, (_, n) => `${String(from + Math.floor(n / 2)).padStart(2, "0")}:${n % 2 ? "30" : "00"}`), [from, to]);
  const show = (x: string) => { const [h, m] = x.split(":").map(Number); return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "am" : "pm"}`; };
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {   // bring the chosen time (or the morning) into view, without moving the page
    const el = box.current; const chip = el?.querySelector<HTMLElement>('[aria-pressed="true"]') || el?.querySelector<HTMLElement>('[data-slot="09:00"]');
    if (el && chip) el.scrollLeft = chip.offsetLeft - el.offsetLeft - 8;
  }, []);
  return <div ref={box} className="rcl-slots" role="group" aria-label={label}>{slots.map(s => <button key={s} type="button" data-slot={s} aria-pressed={s === value} className={`rcl-chip${s === value ? " is-dark" : ""}`} onClick={() => onChange(s)}>{show(s)}</button>)}</div>;
}

type Option = {id: string; title: string; text?: string; icon: ReactNode; find: string; names?: string[]; order?: number; sub?: string};
const LIMIT = 60;   // search results shown at once
type Group = {key: string; label: string; icon: ReactNode; options: Option[]};
/** Extra results fetched from the server as the person types (post office areas); choosing one turns it into a listed id first. */
type Remote = {search: (q: string) => Promise<Option[]>; choose: (id: string) => Promise<string>};   // each option's sub is its section ("Temples", "Post office areas")

/** A button that opens a sheet listing grouped options with a search box: used for services and places.
 *  One choice closes the sheet; with multi, each tap ticks or unticks and Done closes it.
 *  browse (long lists such as every place in India): the sheet opens on the groups (states); tap one to see its places; search looks everywhere. */
function SheetPicker({label, title, placeholder, groups, selected, onPick, shown, nothing, multi, footer, hideLabel, browse, disabled, remote}: {label: string; title: string; placeholder?: string; groups: Group[];
    selected: string[]; onPick: (id: string) => void; shown: ReactNode; nothing: string; multi?: boolean; footer?: (close: () => void) => ReactNode; hideLabel?: boolean; browse?: boolean; disabled?: boolean;
    remote?: Remote}) {
  const [open, setOpen] = useState(false); const [q, setQ] = useState(""); const [inGroup, setInGroup] = useState(""); const body = useRef<HTMLDivElement>(null); const opener = useRef<HTMLButtonElement>(null); const search = useRef<HTMLInputElement>(null); const sheet = useRef<HTMLDivElement>(null);
  const id = useId();
  useEffect(() => {
    if (!open) return; document.body.style.overflow = "hidden";
    if (!search.current) sheet.current?.querySelector<HTMLButtonElement>(".rcl-sheet-body button")?.focus();   // a short list: focus the first choice
    else if (window.matchMedia("(pointer: fine)").matches) search.current.focus();   // phones: no keyboard popping up over the list
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    const back = opener.current;   // focus returns to the button when the sheet closes
    window.addEventListener("keydown", key); return () => { window.removeEventListener("keydown", key); document.body.style.overflow = ""; back?.focus(); };
  }, [open]);
  const needle = q.trim().toLowerCase();
  const [found, setFound] = useState<{q: string; items: Option[]} | null>(null); const [busy, setBusy] = useState(""); const [problem, setProblem] = useState("");
  const asking = !!remote && needle.length >= 2;
  useEffect(() => {
    if (!remote || needle.length < 2) return;
    let live = true; const t = window.setTimeout(() => remote.search(needle).then(items => { if (live) setFound({q: needle, items}); }).catch(() => { if (live) setFound({q: needle, items: []}); }), 300);
    return () => { live = false; window.clearTimeout(t); };
  }, [remote, needle]);
  const far = asking && found?.q === needle ? found.items : [];
  const close = () => { setOpen(false); setQ(""); setInGroup(""); };
  const pick = (x: string) => { onPick(x); if (!multi) close(); };
  const pickFar = async (x: string) => {
    if (!remote || busy) return; setBusy(x); setProblem("");
    try { const listed = await remote.choose(x); setFound(null); pick(listed); }
    catch { setProblem("That area could not be added just now. Please try again."); }
    finally { setBusy(""); }
  };
  const farOption = (o: Option) => <li key={o.id}><button type="button" disabled={!!busy} aria-busy={busy === o.id} onClick={() => void pickFar(o.id)}>
    {o.icon}<span><strong>{o.title}</strong>{o.text && <small>{busy === o.id ? "Adding…" : o.text}</small>}</span></button></li>;
  const enter = (key: string) => { setInGroup(key); body.current?.scrollTo(0, 0); };
  const option = (o: Option) => { const on = selected.includes(o.id);
    return <li key={o.id}><button type="button" aria-pressed={on} className={on ? "is-on" : ""} onClick={() => pick(o.id)}>
      {o.icon}<span><strong>{o.title}</strong>{o.text && <small>{o.text}</small>}</span>{on && <Check aria-hidden="true"/>}</button></li>; };
  const groupButton = (g: Group) => { const chosen = g.options.filter(o => selected.includes(o.id)).length;
    return <li key={g.key}><button type="button" className="rcl-sheet-group" onClick={() => { setQ(""); enter(g.key); }}>{g.icon}
      <span><strong>{g.label}</strong><small>{g.options.length} place{g.options.length === 1 ? "" : "s"}{chosen ? ` · ${chosen} chosen` : ""}</small></span><ChevronRight aria-hidden="true"/></button></li>; };
  const farList = <>{[...new Set(far.map(o => o.sub || ""))].map(sub => <section key={sub}>{sub && <h3>{sub}</h3>}<ul>{far.filter(o => (o.sub || "") === sub).map(farOption)}</ul></section>)}
    {problem && <p className="form-error" role="alert">{problem}</p>}</>;
  const waiting = asking && found?.q !== needle;
  let content: ReactNode;
  if (needle && browse) {   // everywhere: names starting with the words first, then other spellings, then anything mentioning them
    const rank = (o: Option) => { const n = o.names || [o.title.toLowerCase()];
      return n[0].startsWith(needle) ? 0 : n.some(x => x.startsWith(needle)) ? 1 : n.some(x => x.includes(needle)) ? 2 : 3; };
    const hits = groups.flatMap(g => g.options.filter(o => o.find.toLowerCase().includes(needle))).map(o => ({o, r: rank(o)}))
      .sort((a, b) => a.r - b.r || (a.o.order ?? 0) - (b.o.order ?? 0) || a.o.title.localeCompare(b.o.title));
    const states = groups.filter(g => g.label.toLowerCase().startsWith(needle));
    content = hits.length || states.length || far.length ? <>
      {states.length > 0 && <section><ul>{states.map(groupButton)}</ul></section>}
      {hits.length > 0 && <section><ul>{hits.slice(0, LIMIT).map(h => option(h.o))}</ul></section>}
      {hits.length > LIMIT && <p className="muted rcl-sheet-more">Showing {LIMIT} of {hits.length}. Type more of the name to narrow it down.</p>}
      {farList}</>
      : <p className="muted">{waiting ? "Searching…" : nothing.replace("{q}", q)}</p>;
  } else if (browse && !inGroup) {
    const chosen = groups.flatMap(g => g.options).filter(o => selected.includes(o.id));
    content = <>{multi && chosen.length > 0 && <section><h3>Chosen ({chosen.length})</h3><ul>{chosen.map(option)}</ul></section>}
      <section><h3>Choose a state</h3><ul>{groups.map(groupButton)}</ul></section></>;
  } else if (browse) {
    const g = groups.find(x => x.key === inGroup);
    const subs = [...new Set((g?.options || []).map(o => o.sub || ""))];
    content = <><button type="button" className="rcl-sheet-back" onClick={() => enter("")}><ArrowLeft aria-hidden="true"/>All states</button>
      {g && <section><h3>{g.icon}{g.label}</h3>{subs.map(sub => <div key={sub} className="rcl-sheet-sub">{sub && <h4>{sub}</h4>}
        <ul>{g.options.filter(o => (o.sub || "") === sub).map(option)}</ul></div>)}</section>}</>;
  } else {
    const shownGroups = groups.map(g => ({...g, options: g.options.filter(o => !needle || o.find.toLowerCase().includes(needle))})).filter(g => g.options.length);
    content = shownGroups.length || far.length ? <>{shownGroups.map(g => <section key={g.key}>{g.label && <h3>{g.icon}{g.label}</h3>}<ul>{g.options.map(option)}</ul></section>)}{farList}</>
      : <p className="muted">{waiting ? "Searching…" : nothing.replace("{q}", q)}</p>;   // a short list: search results from the server below it
  }
  return <div className="rcl-picker"><span className={hideLabel ? "sr-only" : "rcl-picker-label"} id={`${id}-label`}>{label}</span>
    <button ref={opener} type="button" className={`rcl-picker-button${selected.length ? " is-chosen" : ""}`} aria-labelledby={`${id}-label ${id}-value`} aria-haspopup="dialog" disabled={disabled} onClick={() => setOpen(true)}>
      <span id={`${id}-value`} className="rcl-picker-value">{shown}</span><ChevronDown aria-hidden="true"/></button>
    {open && <div className="rcl-sheet-backdrop" onClick={close}>
      <div ref={sheet} className="rcl-sheet" role="dialog" aria-modal="true" aria-label={title} onClick={e => e.stopPropagation()}>
        <div className="rcl-sheet-head"><h2>{title}</h2><button type="button" aria-label="Close" onClick={close}><X aria-hidden="true"/></button></div>
        {placeholder !== undefined && <label className="rcl-sheet-search"><Search aria-hidden="true"/><span className="sr-only">Search</span><input ref={search} type="search" placeholder={placeholder} value={q} onChange={e => setQ(e.target.value)}/></label>}
        <div ref={body} className="rcl-sheet-body">{content}
          {footer?.(close)}</div>
        {multi && <div className="rcl-sheet-foot"><button type="button" className="button-primary" onClick={close}>Done{selected.length ? ` (${selected.length} chosen)` : ""}</button></div>}</div></div>}</div>;
}

/** The service, chosen from a sheet that lists every group with its icons, with a search box. */
export function ServicePicker({services, categories, value, onChange}: {services: Service[]; categories: Record<string, string>; value: string; onChange: (id: string) => void}) {
  const chosen = services.find(s => s.id === value);
  const groups = Object.entries(categories).map(([key, label]) => { const g = GROUP[key] || GROUP.other;
    return {key, label, icon: <IconTile icon={g.icon} tone={g.tone} size="sm"/>, options: services.filter(s => s.category === key).map(s => ({id: s.id, title: s.name, text: s.description,
      icon: <IconTile icon={serviceIcon(s.code, s.category)} tone={tone(s.category)}/>, find: `${s.name} ${s.description} ${label}`}))}; });
  return <SheetPicker label="Service" title="Choose a service" placeholder="Search, e.g. shraddh, pooja, visit" groups={groups} selected={value ? [value] : []} onPick={onChange}
    nothing="No service matches “{q}”."
    shown={chosen ? <><IconTile icon={serviceIcon(chosen.code, chosen.category)} tone={tone(chosen.category)} size="sm"/><span><strong>{chosen.name}</strong><small>{categories[chosen.category]}</small></span></> : "Choose a service"}/>;
}

export type Place = {id: string; name: string; state: string; district?: string; kind?: string; parent?: string; aliases?: string[]; parent_id?: string | null};
const KIND_TEXT: Record<string, string> = {city: "City", town: "Town", area: "Area or village", temple: "Temple"};
const SOURCES = "Places, post office areas and temples include data from GeoNames (CC BY 4.0), India Post, Wikidata and © OpenStreetMap contributors (ODbL).";

/** "Redi (Vengurla)" for an area or temple, the name alone otherwise. */
export const placeName = (p: Place) => p.parent ? `${p.name} (${p.parent})` : p.name;

/** Places grouped by state, each state's places by district: cities and towns first, then areas and temples. Search knows other spellings (Bombay, Redi Ganpati). */
function placeGroups(places: Place[]): Group[] {
  const order = (p: Place) => (p.kind === "city" ? 0 : p.kind === "area" ? 2 : p.kind === "temple" ? 3 : 1);
  const byState = new Map<string, Place[]>();
  for (const p of places) { const k = p.state || "Other"; byState.set(k, [...(byState.get(k) || []), p]); }
  return [...byState.keys()].sort().map(key => ({key, label: key, icon: <IconTile icon={MapIcon} tone="teal" size="sm"/>,
    options: (byState.get(key) || []).sort((a, b) => (a.district || "~").localeCompare(b.district || "~") || order(a) - order(b) || a.name.localeCompare(b.name)).map(p => ({id: p.id, title: p.name,
      text: [p.kind === "area" || p.kind === "temple" ? (p.parent ? `${p.kind === "temple" ? "Temple in" : "In"} ${p.parent}` : KIND_TEXT[p.kind]) : KIND_TEXT[p.kind || "city"], [p.district, p.state].filter(Boolean).join(", "),
        (p.aliases || []).length ? `also ${(p.aliases || []).slice(0, 3).join(", ")}` : ""].filter(Boolean).join(" · "),
      icon: <IconTile icon={p.kind === "temple" ? Landmark : MapPin} tone={p.kind === "temple" ? "saffron" : "teal"}/>, find: `${p.name} ${p.parent || ""} ${p.district || ""} ${p.state} ${(p.aliases || []).join(" ")}`,
      names: [p.name.toLowerCase(), ...(p.aliases || []).map(a => a.toLowerCase())], order: order(p), sub: p.district || "Other places"}))}));
}

type PlaceRow = [string, string, string, string, number, string, string[], string];
type Scope = "portal" | "public";
const placeLists: Record<string, Promise<Place[]>> = {};
const placeWatchers = new Set<(scope: Scope, places: Place[]) => void>();

/** Every listed place (several thousand), fetched once per visit. scope: portal (signed in) or public (sign-up). */
export function loadPlaces(scope: Scope = "portal"): Promise<Place[]> {
  return placeLists[scope] ??= api.request<{states: string[]; places: PlaceRow[]}>(`/reclaim/${scope}/places`)
    .then(r => r.places.map(([id, name, kind, district, state, parent, aliases, parent_id]) => ({id, name, kind, district, state: r.states[state], parent, aliases, parent_id})))
    .catch(x => { delete placeLists[scope]; throw x; });
}

/** A place just added to the list (an area or temple chosen in a sheet): every open picker sees it. */
async function addPlace(scope: Scope, place: Place) {
  const now = await loadPlaces(scope).catch(() => [] as Place[]);
  const next = [...now.filter(p => p.id !== place.id), place];
  placeLists[scope] = Promise.resolve(next); placeWatchers.forEach(f => f(scope, next));
}

export function usePlaces(scope: Scope = "portal"): Place[] | null {
  const [places, setPlaces] = useState<Place[] | null>(null);
  useEffect(() => { let live = true; loadPlaces(scope).then(x => { if (live) setPlaces(x); }).catch(() => undefined);
    const watch = (s: Scope, x: Place[]) => { if (s === scope) setPlaces(x); }; placeWatchers.add(watch);
    return () => { live = false; placeWatchers.delete(watch); }; }, [scope]);
  return places;
}

type Found = {type: "area"; id: number; name: string; pincode: string; district: string; state: string}
  | {type: "temple"; id: number; name: string; near: string; district: string; state: string; group: string; religion: string};
const remotes: Record<string, Remote> = {};
/** Places fetched as people type and listed once someone picks them: temples and other places of worship (hand-checked major temples,
 *  Wikidata, OpenStreetMap) and post office areas (India Post, via GeoNames: Andheri East, Ghatkopar West… by name or PIN).
 *  temples: false leaves temples out (where people say where they live). */
function placeSearch(scope: Scope, temples: boolean): Remote {
  return remotes[`${scope}:${temples}`] ??= {
    search: q => api.request<{items: Found[]}>(`/reclaim/${scope}/places/search?q=${encodeURIComponent(q)}`).then(r => r.items.filter(x => temples || x.type === "area").map(x => x.type === "temple"
      ? {id: `t:${x.id}`, title: x.name, sub: "Temples and places of worship", find: x.name, icon: <IconTile icon={Landmark} tone="saffron"/>,
        text: [x.group, `near ${x.near}`, [x.district, x.state].filter(Boolean).join(", ")].filter(Boolean).join(" · ")}
      : {id: `a:${x.id}`, title: x.name, sub: "Post office areas", find: x.name, icon: <IconTile icon={MapPin} tone="teal"/>,
        text: [`PIN ${x.pincode}`, [x.district, x.state].filter(Boolean).join(", ")].join(" · ")})),
    choose: async id => { const [kind, n] = id.split(":");
      const p = await api.request<Place>(`/reclaim/${scope}/places/adopt`, "POST", kind === "t" ? {temple_id: Number(n)} : {locality_id: Number(n)});
      await addPlace(scope, p); return p.id; }};
}

/** One place: a city, town, or an area or temple within one. areas: also search post office areas (and temples, with temples) as people type. */
export function CityPicker({cities, value, onChange, label = "City", title = "Choose a place", empty = "Choose a place", areas, temples = false}: {cities: Place[]; value: string; onChange: (id: string) => void;
    label?: string; title?: string; empty?: string; areas?: Scope; temples?: boolean}) {
  const chosen = cities.find(c => c.id === value);
  const groups = useMemo(() => placeGroups(cities), [cities]);
  return <SheetPicker label={label} title={title} placeholder={areas ? (temples ? "Search a place, temple, area or PIN, e.g. Trimbakeshwar, Andheri" : "Search a place, area or PIN, e.g. Andheri, 400086") : "Search, e.g. Pune, Vengurla, Redi"} groups={groups} remote={areas ? placeSearch(areas, temples) : undefined} selected={value ? [value] : []} onPick={onChange}
    nothing="Nothing matches “{q}”." browse={cities.length > 40} disabled={!cities.length && !value && !areas} footer={cities.length > 40 || areas ? () => <p className="rcl-sheet-source">{SOURCES}</p> : undefined}
    shown={chosen ? <><IconTile icon={chosen.kind === "temple" ? Landmark : MapPin} tone={chosen.kind === "temple" ? "saffron" : "teal"} size="sm"/><span><strong>{placeName(chosen)}</strong><small>{[chosen.district, chosen.state].filter(Boolean).join(", ")}</small></span></> : cities.length || areas ? empty : "Loading places…"}/>;
}

/** Several places, e.g. the places a provider serves, temples included. */
export function PlacesPicker({places, value, onChange, label, footer, areas}: {places: Place[]; value: string[]; onChange: (ids: string[]) => void; label: string;
    footer?: (close: () => void) => ReactNode; areas?: Scope}) {
  const chosen = places.filter(p => value.includes(p.id));
  const toggle = (x: string) => onChange(value.includes(x) ? value.filter(y => y !== x) : [...value, x]);
  const groups = useMemo(() => placeGroups(places), [places]);
  return <SheetPicker label={label} title="Places you serve" placeholder={areas ? "Search a place, temple, area or PIN, e.g. Vengurla, Trimbakeshwar, Andheri" : "Search, e.g. Vengurla, Redi, Malvan"} groups={groups} remote={areas ? placeSearch(areas, true) : undefined} selected={value} onPick={toggle} multi browse={places.length > 40} disabled={!places.length}
    footer={close => <>{footer?.(close)}{places.length > 40 && <p className="rcl-sheet-source">{SOURCES}</p>}</>}
    nothing="Nothing matches “{q}”."
    shown={chosen.length ? <><IconTile icon={MapPin} tone="teal" size="sm"/><span><strong>{chosen.length} place{chosen.length > 1 ? "s" : ""}</strong>
      <small>{chosen.slice(0, 4).map(placeName).join(", ")}{chosen.length > 4 ? ` and ${chosen.length - 4} more` : ""}</small></span></> : "Choose places"}/>;
}

export type Choice = {value: string; label: string; text?: string; icon?: ReactNode};

/** Any short list (country, group, kind…) in the same sheet as services and places, instead of a plain dropdown.
 *  A search box appears when the list is long. */
export function ChoicePicker({label, title, value, onChange, choices, empty = "Choose…", hideLabel, searchHint}: {label: string; title?: string; value: string;
    onChange: (v: string) => void; choices: Choice[]; empty?: string; hideLabel?: boolean; searchHint?: string}) {
  const chosen = choices.find(c => c.value === value);
  const groups: Group[] = [{key: "all", label: "", icon: null, options: choices.map(c => ({id: c.value, title: c.label, text: c.text, icon: c.icon ?? null, find: `${c.label} ${c.text || ""}`}))}];
  return <SheetPicker label={label} hideLabel={hideLabel} title={title || label} placeholder={choices.length > 8 ? (searchHint || "Search") : undefined} groups={groups} selected={value ? [value] : []}
    onPick={onChange} nothing="Nothing matches “{q}”."
    shown={chosen ? <>{chosen.icon}<span><strong>{chosen.label}</strong>{chosen.text && <small>{chosen.text}</small>}</span></> : empty}/>;
}

/** A service group with its icon, for ChoicePicker. */
export const groupChoices = (categories: Record<string, string>): Choice[] => Object.entries(categories).map(([k, l]) => { const g = GROUP[k] || GROUP.other;
  return {value: k, label: l, icon: <IconTile icon={g.icon} tone={g.tone} size="sm"/>}; });
