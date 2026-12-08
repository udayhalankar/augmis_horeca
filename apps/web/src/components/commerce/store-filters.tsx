"use client";
/* Catalogue filter panel: collapsible groups (availability, category tree, type, highlights, rating and product attributes
   such as Brand, Material, Colour or Size). Counts come from the server and respect the other active filters. */
import {useState} from "react";
import {Check, ChevronDown, LayoutGrid, Minus, Plus, SlidersHorizontal, Star, X} from "lucide-react";
import "./store-filters.css";

export type FacetValue = {value: string; label?: string; count: number};
export type StoreFacets = {availability: FacetValue[]; kind: FacetValue[]; flags: FacetValue[]; rating: FacetValue[]; attributes: {label: string; values: FacetValue[]}[]};
export type FacetSelection = {availability: string[]; kind: string[]; flag: string[]; rating: string; attr: string[]};
export const NO_FACETS: FacetSelection = {availability: [], kind: [], flag: [], rating: "", attr: []};
export const facetQuery = (f: FacetSelection): [string, string][] => [...f.availability.map(v => ["availability", v] as [string, string]), ...f.kind.map(v => ["kind", v] as [string, string]), ...f.flag.map(v => ["flag", v] as [string, string]), ...(f.rating ? [["rating", f.rating] as [string, string]] : []), ...f.attr.map(v => ["attr", v] as [string, string])];
export const activeCount = (f: FacetSelection) => f.availability.length + f.kind.length + f.flag.length + (f.rating ? 1 : 0) + f.attr.length;

type Category = {id: string; name: string; parent_id: string | null; product_count?: number};

function Group({title, children, defaultOpen = true, count = 0}: {title: string; children: React.ReactNode; defaultOpen?: boolean; count?: number}) {
  const [open, setOpen] = useState(defaultOpen);
  return <section className={`sfl-group${open ? " is-open" : ""}`}>
    <h4><button type="button" aria-expanded={open} onClick={() => setOpen(!open)}><span>{title}{count > 0 && <b>{count}</b>}</span><ChevronDown aria-hidden="true"/></button></h4>
    {open && <div className="sfl-body">{children}</div>}
  </section>;
}

function CheckRow({checked, label, count, onChange, radio}: {checked: boolean; label: React.ReactNode; count?: number; onChange: () => void; radio?: boolean}) {
  return <button type="button" role={radio ? "radio" : "checkbox"} aria-checked={checked} className={`sfl-check${radio ? " is-radio" : ""}`} onClick={onChange}>
    <span className="sfl-box" aria-hidden="true">{checked && (radio ? <i/> : <Check/>)}</span><span className="sfl-label">{label}</span>{count !== undefined && <small>{count}</small>}
  </button>;
}

function Values({label, values, selected, onToggle}: {label: string; values: FacetValue[]; selected: string[]; onToggle: (v: string) => void}) {
  const [all, setAll] = useState(false); const [q, setQ] = useState("");
  const shown = values.filter(v => !q || v.value.toLowerCase().includes(q.toLowerCase()));
  const visible = all || q ? shown : shown.slice(0, 6);
  return <>
    {values.length > 8 && <input className="sfl-search" aria-label={`Search ${label}`} placeholder={`Search ${label.toLowerCase()}…`} value={q} onChange={e => setQ(e.target.value)}/>}
    {visible.map(v => <CheckRow key={v.value} checked={selected.includes(`${label}:${v.value}`)} label={v.value} count={v.count} onChange={() => onToggle(`${label}:${v.value}`)}/>)}
    {!q && shown.length > 6 && <button type="button" className="sfl-more" onClick={() => setAll(!all)}>{all ? "Show less" : `Show all ${shown.length}`}</button>}
  </>;
}

export function FilterPanel({categories, picked, onTogglePicked, onClearPicked, onOpenPicker, facets, value, onChange}: {
  categories: Category[]; picked: string[]; onTogglePicked: (id: string) => void; onClearPicked: () => void; onOpenPicker: () => void;
  facets?: StoreFacets; value: FacetSelection; onChange: (next: FacetSelection) => void;
}) {
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [mobileOpen, setMobileOpen] = useState(false);
  const toggle = (key: "availability" | "kind" | "flag" | "attr", v: string) => onChange({...value, [key]: value[key].includes(v) ? value[key].filter(x => x !== v) : [...value[key], v]});
  const tops = categories.filter(c => !c.parent_id);
  const children = (id: string) => categories.filter(c => c.parent_id === id);
  const total = activeCount(value) + picked.length;
  const clearAll = () => { onChange(NO_FACETS); onClearPicked(); };
  const chips: [string, () => void][] = [
    ...picked.map(id => [categories.find(c => c.id === id)?.name || "Category", () => onTogglePicked(id)] as [string, () => void]),
    ...value.availability.map(v => [facets?.availability.find(f => f.value === v)?.label || v, () => toggle("availability", v)] as [string, () => void]),
    ...value.kind.map(v => [facets?.kind.find(f => f.value === v)?.label || v, () => toggle("kind", v)] as [string, () => void]),
    ...value.flag.map(v => [v === "is_new" ? "New arrivals" : "Featured", () => toggle("flag", v)] as [string, () => void]),
    ...(value.rating ? [[`${value.rating}★ & up`, () => onChange({...value, rating: ""})] as [string, () => void]] : []),
    ...value.attr.map(v => [v.replace(":", ": "), () => toggle("attr", v)] as [string, () => void]),
  ];

  return <aside className={`sfl${mobileOpen ? " is-mobile-open" : ""}`} aria-label="Filters">
    <button type="button" className="sfl-mobile-toggle" aria-expanded={mobileOpen} onClick={() => setMobileOpen(!mobileOpen)}><SlidersHorizontal aria-hidden="true"/>Filters{total > 0 && <b>{total}</b>}<ChevronDown aria-hidden="true"/></button>
    <div className="sfl-panel">
      <header className="sfl-head"><h3>Filters</h3>{total > 0 && <button type="button" onClick={clearAll}>Clear all</button>}</header>
      {chips.length > 0 && <ul className="sfl-chips" aria-label="Active filters">{chips.map(([label, remove], i) => <li key={i}><button type="button" onClick={remove} aria-label={`Remove filter ${label}`}>{label}<X aria-hidden="true"/></button></li>)}</ul>}

      {facets && facets.availability.length > 0 && <Group title="Availability" count={value.availability.length}>
        {facets.availability.map(f => <CheckRow key={f.value} checked={value.availability.includes(f.value)} label={f.label} count={f.count} onChange={() => toggle("availability", f.value)}/>)}
      </Group>}

      {tops.length > 0 && <Group title="Category" count={picked.length}>
        <ul className="sfl-tree">{tops.map(c => { const kids = children(c.id); const open = expanded[c.id]; return <li key={c.id}>
          <div className="sfl-tree-row">
            {kids.length > 0 ? <button type="button" className="sfl-expand" aria-expanded={!!open} aria-label={`${open ? "Collapse" : "Expand"} ${c.name}`} onClick={() => setExpanded({...expanded, [c.id]: !open})}>{open ? <Minus aria-hidden="true"/> : <Plus aria-hidden="true"/>}</button> : <span className="sfl-expand-spacer"/>}
            <CheckRow checked={picked.includes(c.id)} label={c.name} count={c.product_count} onChange={() => onTogglePicked(c.id)}/>
          </div>
          {open && <ul>{kids.map(k => <li key={k.id}><CheckRow checked={picked.includes(k.id)} label={k.name} count={k.product_count} onChange={() => onTogglePicked(k.id)}/></li>)}</ul>}
        </li>; })}</ul>
        <button type="button" className="sfl-pictures" onClick={onOpenPicker}><LayoutGrid aria-hidden="true"/>Browse with pictures</button>
      </Group>}

      {facets && facets.kind.length > 1 && <Group title="Product type" count={value.kind.length} defaultOpen={false}>
        {facets.kind.map(f => <CheckRow key={f.value} checked={value.kind.includes(f.value)} label={f.label} count={f.count} onChange={() => toggle("kind", f.value)}/>)}
      </Group>}

      {facets && facets.flags.length > 0 && <Group title="Highlights" count={value.flag.length} defaultOpen={false}>
        {facets.flags.map(f => <CheckRow key={f.value} checked={value.flag.includes(f.value)} label={f.label} count={f.count} onChange={() => toggle("flag", f.value)}/>)}
      </Group>}

      {facets && facets.rating.length > 0 && <Group title="Customer rating" count={value.rating ? 1 : 0} defaultOpen={false}>
        <div role="radiogroup" aria-label="Customer rating">{facets.rating.map(f => <CheckRow key={f.value} radio checked={value.rating === f.value} label={<span className="sfl-stars">{[1, 2, 3, 4, 5].map(i => <Star key={i} aria-hidden="true" className={i <= Number(f.value) ? "is-on" : ""}/>)}<span>& up</span></span>} count={f.count} onChange={() => onChange({...value, rating: value.rating === f.value ? "" : f.value})}/>)}</div>
      </Group>}

      {facets?.attributes.map(a => <Group key={a.label} title={a.label} count={value.attr.filter(v => v.startsWith(`${a.label}:`)).length} defaultOpen={false}>
        <Values label={a.label} values={a.values} selected={value.attr} onToggle={v => toggle("attr", v)}/>
      </Group>)}
    </div>
  </aside>;
}
