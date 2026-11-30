"use client";
/* Visual category picker for the storefront: photo tiles with a tinted overlay and an icon,
   shown as a preview row on the page and as a multi-select modal (checkbox per tile). */
import {createElement, useEffect, useRef, useState} from "react";
import type {LucideIcon} from "lucide-react";
import {Armchair, Box, Carrot, Check, ChefHat, Coffee, Croissant, CupSoda, Droplets, Drumstick, Fan, FireExtinguisher, Flower2, Forklift, GlassWater,
  Lightbulb, Leaf, LayoutGrid, Martini, MonitorSmartphone, Package, Palette, Sandwich, ScrollText, Search, Shirt, ShoppingBag, ShowerHead, Soup, Sparkles,
  SprayCan, BedDouble, TentTree, Trees, UtensilsCrossed, Wheat, X} from "lucide-react";
import type {StoreCategory} from "@nexahoreca/api-client";
import "./category-picker.css";

export type PickerCategory = StoreCategory;

const ICONS: [RegExp, LucideIcon][] = [
  [/furniture/i, Armchair], [/bakery/i, Croissant], [/kitchen/i, ChefHat], [/material handling/i, Forklift],
  [/furnishing|linen/i, BedDouble], [/tableware|cutlery|plates/i, UtensilsCrossed], [/\bac\b|fan|ventilation/i, Fan],
  [/\bbar\b|barware/i, Martini], [/bathroom/i, ShowerHead], [/electrical|lighting/i, Lightbulb], [/security|fire/i, FireExtinguisher],
  [/architecture|interior|landscap/i, Trees], [/point of sale|pos\b|technology/i, MonitorSmartphone], [/entertainment|outdoor/i, TentTree],
  [/dairy|poultry|meat|fish/i, Drumstick], [/vegetable|fruit/i, Carrot], [/grain|pulse|spice/i, Wheat], [/florist|flower/i, Flower2],
  [/uniform|apparel/i, Shirt], [/housekeeping|cleaning/i, SprayCan], [/hygiene/i, Droplets], [/packaging|storage/i, Package],
  [/wellness|spa/i, Sparkles], [/beverage|coffee|tea/i, Coffee], [/art|decor/i, Palette], [/eco|innovation|sustain/i, Leaf],
  [/cup/i, CupSoda], [/food box|boxes/i, Box], [/bowl/i, Soup], [/tissue|napkin/i, ScrollText], [/bag/i, ShoppingBag],
  [/wrap/i, Sandwich], [/straw/i, GlassWater],
];
const iconFor = (name: string) => ICONS.find(([re]) => re.test(name))?.[1] || LayoutGrid;

function Tile({category, tone, checked, onClick, selectable}: {category: PickerCategory; tone: number; checked?: boolean; onClick: () => void; selectable?: boolean}) {
  const icon = iconFor(category.name);
  const count = category.product_count;
  return <button type="button" className={`catp-tile tone-${tone % 6}${checked ? " is-checked" : ""}`} onClick={onClick}
    {...(selectable ? {role: "checkbox", "aria-checked": !!checked} : {})} aria-label={`${category.name}${count ? `, ${count} products` : ""}`}>
    {category.image_url ? <img src={`/api${category.image_url}`} alt="" loading="lazy"/> : null}
    <span className="catp-shade" aria-hidden="true"/>
    {selectable && <span className="catp-check" aria-hidden="true">{checked && <Check/>}</span>}
    {!!count && <span className="catp-count" aria-hidden="true">{count}</span>}
    <span className="catp-icon" aria-hidden="true">{createElement(icon)}</span>
    <span className="catp-name">{category.name}</span>
  </button>;
}

/** On-page preview: the first few categories as photo tiles plus a button that opens the full picker. */
export function CategoryShowcase({categories, onPick, onOpen}: {categories: PickerCategory[]; onPick: (id: string) => void; onOpen: () => void}) {
  // One row only: fit as many ~132px tiles as the width allows, keeping the last slot for "All categories".
  const row = useRef<HTMLDivElement>(null);
  const [slots, setSlots] = useState(8);
  useEffect(() => {
    const element = row.current; if (!element) return;
    const fit = () => { const gap = parseFloat(getComputedStyle(element).columnGap) || 12; setSlots(Math.max(2, Math.floor((element.clientWidth + gap) / ((element.clientWidth < 600 ? 96 : 132) + gap)))); };
    fit(); const observer = new ResizeObserver(fit); observer.observe(element); return () => observer.disconnect();
  }, []);
  const shown = categories.slice(0, slots - 1);
  return <div ref={row} className="catp-showcase" style={{gridTemplateColumns: `repeat(${slots}, minmax(0, 1fr))`}}>
    {shown.map((c, i) => <Tile key={c.id} category={c} tone={i} onClick={() => onPick(c.id)}/>)}
    <button type="button" className="catp-all" onClick={onOpen}><LayoutGrid aria-hidden="true"/><strong>All categories</strong><small>{categories.length} categories</small><small>choose several</small></button>
  </div>;
}

/** Multi-select modal. Applies the selection only when the customer confirms. */
export function CategoryPicker({categories, selected, onApply, onClose}: {categories: PickerCategory[]; selected: string[]; onApply: (ids: string[]) => void; onClose: () => void}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [picked, setPicked] = useState<string[]>(selected);
  const [filter, setFilter] = useState("");
  useEffect(() => {
    const element = dialog.current; if (!element) return;
    const overflow = document.body.style.overflow; document.body.style.overflow = "hidden";
    if (!element.open) element.showModal();
    return () => { document.body.style.overflow = overflow; };
  }, []);
  const shown = categories.filter(c => c.name.toLowerCase().includes(filter.trim().toLowerCase()));
  const toggle = (id: string) => setPicked(p => p.includes(id) ? p.filter(x => x !== id) : [...p, id]);
  const total = categories.filter(c => picked.includes(c.id)).reduce((s, c) => s + (c.product_count || 0), 0);

  return <dialog ref={dialog} className="catp-dialog" aria-labelledby="catp-title" onCancel={e => { e.preventDefault(); onClose(); }} onClick={e => { if (e.target === e.currentTarget) onClose(); }}>
    <div className="catp-frame">
      <header className="catp-head">
        <div><h2 id="catp-title">Shop by category</h2><p>Tick one or more categories, then show their products.</p></div>
        <label className="catp-search"><Search aria-hidden="true"/><input aria-label="Find a category" placeholder="Find a category…" value={filter} onChange={e => setFilter(e.target.value)}/></label>
        <button type="button" className="catp-close" aria-label="Close" onClick={onClose}><X aria-hidden="true"/></button>
      </header>
      <div className="catp-body">
        {shown.length ? <div className="catp-grid">{shown.map(c => <Tile key={c.id} category={c} tone={categories.indexOf(c)} selectable checked={picked.includes(c.id)} onClick={() => toggle(c.id)}/>)}</div>
          : <p className="catp-empty">No category matches “{filter}”.</p>}
      </div>
      <footer className="catp-foot">
        <span>{picked.length ? <><strong>{picked.length}</strong> selected{total ? ` · ${total} products` : ""}</> : "No category selected: all products are shown."}</span>
        <div>
          {picked.length > 0 && <button type="button" className="button-secondary" onClick={() => setPicked([])}>Clear</button>}
          {shown.length > 0 && shown.some(c => !picked.includes(c.id)) && <button type="button" className="button-secondary" onClick={() => setPicked([...new Set([...picked, ...shown.map(c => c.id)])])}>Select {filter ? "shown" : "all"}</button>}
          <button type="button" className="button-primary" onClick={() => onApply(picked)}>{picked.length ? `Show products` : "Show all products"}</button>
        </div>
      </footer>
    </div>
  </dialog>;
}
