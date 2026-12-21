"use client";
/* Storefront product page: gallery, configurable options, quantity, price check, details/specs tabs,
   related products and recently viewed. Rendered inside the storefront shell at /shop/[slug]/p/[key]. */
import {useCallback, useEffect, useMemo, useRef, useState, type ReactNode} from "react";
import Link from "next/link";
import {Check, ChevronLeft, ChevronRight, Clock, Copy, Download, FileText, Heart, ImageOff, Minus, Package, Plus, ShieldCheck, ShoppingCart, Sparkles, Star, Truck} from "lucide-react";
import {ProductReviews, RatingBadge} from "./product-reviews";
import type {PortalPrice, StoreItem, StoreMember, StoreProduct, StoreVariant} from "@nexahoreca/api-client";
import {api} from "@/lib/api";
import "./product-page.css";

type Recent = {url_key: string; name: string; code: string; image: string | null; kind?: string; options_summary?: string};
const recentKey = (slug: string) => `nexa-recent:${slug}`;
export function readRecent(slug: string): Recent[] { try { return JSON.parse(localStorage.getItem(recentKey(slug)) || "[]") as Recent[]; } catch { return []; } }
function remember(slug: string, item: Recent) { try { localStorage.setItem(recentKey(slug), JSON.stringify([item, ...readRecent(slug).filter(r => r.url_key !== item.url_key)].slice(0, 12))); } catch { /* storage unavailable */ } }

export const productHref = (slug: string, p: {url_key?: string; code: string}) => `/shop/${slug}/p/${encodeURIComponent(p.url_key || p.code.toLowerCase())}`;

/** Small linked card for related / recently viewed rows. */
export function MiniCard({slug, item}: {slug: string; item: {url_key?: string; code: string; name: string; image: string | null; badge?: string; sub?: string}}) {
  return <Link className="pp-mini" href={productHref(slug, item)}>
    <span className="pp-mini-media">{item.image ? <img src={`/api${item.image}`} alt="" loading="lazy"/> : <ImageOff aria-hidden="true"/>}{item.badge && <em>{item.badge}</em>}</span>
    <span className="pp-mini-body"><small>{item.code}</small><strong>{item.name}</strong>{item.sub && <span>{item.sub}</span>}</span>
  </Link>;
}

/** Horizontal product row without a scrollbar: ‹ › buttons page through it and hide at each end. */
function Rail({title, icon, extra, children}: {title: string; icon?: ReactNode; extra?: ReactNode; children: ReactNode}) {
  const row = useRef<HTMLDivElement>(null);
  const [edge, setEdge] = useState({start: true, end: true});
  const measure = useCallback(() => { const el = row.current; if (!el) return; setEdge({start: el.scrollLeft <= 2, end: el.scrollLeft + el.clientWidth >= el.scrollWidth - 2}); }, []);
  useEffect(() => { const el = row.current; if (!el) return; measure(); const observer = new ResizeObserver(measure); observer.observe(el); return () => observer.disconnect(); }, [measure, children]);
  const page = (dir: number) => { const el = row.current; if (el) el.scrollBy({left: dir * Math.max(200, el.clientWidth - 80), behavior: "smooth"}); };
  return <section className="pp-rail" aria-label={title}>
    <div className="pp-rail-head"><h2>{icon}{title}</h2><div className="pp-rail-tools">{extra}
      {!(edge.start && edge.end) && <><button type="button" className="pp-rail-btn" aria-label={`Previous ${title.toLowerCase()}`} disabled={edge.start} onClick={() => page(-1)}><ChevronLeft aria-hidden="true"/></button>
        <button type="button" className="pp-rail-btn" aria-label={`Next ${title.toLowerCase()}`} disabled={edge.end} onClick={() => page(1)}><ChevronRight aria-hidden="true"/></button></>}</div></div>
    <div className="pp-rail-wrap">{!edge.start && <button type="button" className="pp-rail-float is-left" tabIndex={-1} aria-hidden="true" onClick={() => page(-1)}><ChevronLeft/></button>}
      <div ref={row} className="pp-rail-row" onScroll={measure}>{children}</div>
      {!edge.end && <button type="button" className="pp-rail-float is-right" tabIndex={-1} aria-hidden="true" onClick={() => page(1)}><ChevronRight/></button>}</div>
  </section>;
}

export function RecentlyViewed({slug, exclude, title = "Recently viewed"}: {slug: string; exclude?: string; title?: string}) {
  const [items, setItems] = useState<Recent[]>([]);
  useEffect(() => { queueMicrotask(() => setItems(readRecent(slug).filter(r => r.url_key !== exclude).slice(0, 8))); }, [slug, exclude]);
  if (!items.length) return null;
  return <Rail title={title} icon={<Clock aria-hidden="true"/>} extra={<button type="button" className="button-text" onClick={() => { try { localStorage.removeItem(recentKey(slug)); } catch { /* ignore */ } setItems([]); }}>Clear</button>}>
    {items.map(r => <MiniCard key={r.url_key} slug={slug} item={{...r, sub: r.options_summary}}/>)}</Rail>;
}

export type AddLine = {product: StoreProduct; quantity: string; bundle?: {id: string; ref: string; name: string}};
const qtyText = (v: string) => String(Number(v) || 0);
const DOC_LABEL: Record<string, string> = {spec_sheet: "Spec sheet", sds: "Safety data sheet", manual: "Manual", certificate: "Certificate", brochure: "Brochure", other: "Document"};

function Stepper({value, onChange, disabled, label}: {value: string; onChange: (v: string) => void; disabled?: boolean; label: string}) {
  const step = (d: number) => onChange(String(Math.max(0, (Number(value) || 0) + d)));
  return <div className="pp-qty"><div><button type="button" aria-label={`Decrease ${label}`} disabled={disabled} onClick={() => step(-1)}><Minus aria-hidden="true"/></button>
    <input aria-label={label} inputMode="decimal" value={value} disabled={disabled} onChange={e => onChange(e.target.value)}/>
    <button type="button" aria-label={`Increase ${label}`} disabled={disabled} onClick={() => step(1)}><Plus aria-hidden="true"/></button></div></div>;
}

function MemberRow({slug, m, children}: {slug: string; m: StoreMember; children: ReactNode}) {
  return <div className={`pp-set-row${m.availability.can_order === false ? " is-off" : ""}`}>
    {m.images[0] ? <img src={`/api${m.images[0].url}`} alt=""/> : <span className="pp-set-ph"><ImageOff aria-hidden="true"/></span>}
    <div><Link href={productHref(slug, m)}>{m.name}</Link><small>{m.code} · {m.uom_code} · {m.availability.label}</small></div>{children}</div>;
}

/** Grouped: every member is its own cart line; the customer sets each quantity. */
function GroupedBuy({slug, item, busy, canShop, onAddMany}: {slug: string; item: StoreItem; busy: boolean; canShop: boolean; onAddMany: (lines: AddLine[]) => Promise<void>}) {
  const [qty, setQty] = useState<Record<string, string>>(() => Object.fromEntries((item.items || []).map(m => [m.id, qtyText(m.default_qty)])));
  const chosen = (item.items || []).filter(m => Number(qty[m.id]) > 0 && m.availability.can_order !== false);
  return <div className="pp-set">
    {(item.items || []).map(m => <MemberRow key={m.id} slug={slug} m={m}><Stepper label={`Quantity of ${m.name}`} value={qty[m.id] || "0"} disabled={busy || m.availability.can_order === false || !m.qty_editable} onChange={v => setQty({...qty, [m.id]: v})}/></MemberRow>)}
    <div className="pp-kit-summary"><span>{chosen.length} of {(item.items || []).length} items selected · each is added as its own cart line</span>
      <button type="button" className="button-primary pp-add" disabled={busy || !chosen.length} onClick={() => void onAddMany(chosen.map(m => ({product: m, quantity: qty[m.id]})))}><ShoppingCart aria-hidden="true"/>Add selected to cart</button></div>
  </div>;
}

/** Bundle: the customer builds a kit from option groups; components are added together and stay grouped in the cart. */
function BundleBuy({slug, item, busy, canShop, onAddMany, onError, renderPrice}: {slug: string; item: StoreItem; busy: boolean; canShop: boolean; onAddMany: (lines: AddLine[]) => Promise<void>; onError: (e: unknown) => void; renderPrice: (p: PortalPrice) => ReactNode}) {
  const options = item.options || [];
  const [picked, setPicked] = useState<Record<number, string[]>>(() => Object.fromEntries(options.map((o, i) => {
    const defaults = o.items.filter(m => m.is_default && m.availability.can_order !== false).map(m => m.id);
    const single = o.input === "radio" || o.input === "select";
    return [i, defaults.length ? (single ? defaults.slice(0, 1) : defaults) : (o.required && single ? [o.items.find(m => m.availability.can_order !== false)?.id || o.items[0].id] : [])];
  })));
  const [qty, setQty] = useState<Record<string, string>>(() => Object.fromEntries(options.flatMap((o, i) => o.items.map(m => [`${i}:${m.id}`, qtyText(m.default_qty) === "0" ? "1" : qtyText(m.default_qty)]))));
  const [kits, setKits] = useState("1");
  const [total, setTotal] = useState<PortalPrice | null>(null);
  const lines = options.flatMap((o, i) => o.items.filter(m => (picked[i] || []).includes(m.id)).map(m => ({m, q: String((Number(qty[`${i}:${m.id}`]) || 0) * (Number(kits) || 0))}))).filter(l => Number(l.q) > 0);
  const missing = options.filter((o, i) => o.required && !(picked[i] || []).length).map(o => o.title);
  const blocked = lines.some(l => l.m.availability.can_order === false);
  const toggle = (i: number, id: string, single: boolean) => { setTotal(null); setPicked(p => ({...p, [i]: single ? [id] : (p[i] || []).includes(id) ? p[i].filter(x => x !== id) : [...(p[i] || []), id]})); };
  async function price() {
    try {
      const parts = await Promise.all(lines.map(l => api.portalPrice({product_id: l.m.id, quantity: l.q, uom_id: l.m.uom_id})));
      const sum = (k: keyof PortalPrice) => String(parts.reduce((s, p) => s + Number(p[k] as string), 0));
      setTotal({...parts[0], gross_amount: sum("gross_amount"), discount_amount: sum("discount_amount"), net_amount: sum("net_amount"), tax_amount: sum("tax_amount"), total_before_delivery: sum("total_before_delivery"), lines: parts.flatMap(p => p.lines)});
    } catch (e) { onError(e); }
  }
  return <div className="pp-set">
    {options.map((o, i) => { const single = o.input === "radio" || o.input === "select"; return <fieldset key={i} className="pp-bundle-opt"><legend>{o.title} <small>{o.required ? "· required" : "· optional"}{single ? "" : " · choose any"}</small></legend>
      {o.input === "select" ? <select aria-label={o.title} value={(picked[i] || [])[0] || ""} onChange={e => toggle(i, e.target.value, true)}>{!o.required && <option value="">None</option>}{o.items.map(m => <option key={m.id} value={m.id} disabled={m.availability.can_order === false}>{m.name}{m.availability.can_order === false ? " (unavailable)" : ""}</option>)}</select> : null}
      {o.items.filter(m => o.input !== "select" || (picked[i] || []).includes(m.id)).map(m => { const on = (picked[i] || []).includes(m.id); return <MemberRow key={m.id} slug={slug} m={m}>
        <div className="pp-pick-wrap">{o.input !== "select" && <label className="pp-pick"><input type={single ? "radio" : "checkbox"} name={`opt-${i}`} checked={on} disabled={m.availability.can_order === false} onChange={() => single ? toggle(i, m.id, true) : toggle(i, m.id, false)} aria-label={`Choose ${m.name}`}/></label>}
          {on && <Stepper label={`Quantity of ${m.name} per kit`} value={qty[`${i}:${m.id}`]} disabled={busy || !m.qty_editable} onChange={v => { setTotal(null); setQty({...qty, [`${i}:${m.id}`]: v}); }}/>}</div></MemberRow>; })}
      {!single && !o.required && (picked[i] || []).length > 0 && <button type="button" className="button-text" onClick={() => setPicked({...picked, [i]: []})}>Clear choice</button>}
    </fieldset>; })}
    <div className="pp-kit-summary"><span>{missing.length ? `Choose: ${missing.join(", ")}` : `${lines.length} component${lines.length === 1 ? "" : "s"} per kit`}</span>
      <div className="pp-buy-inline"><span>Kits</span><Stepper label="Number of kits" value={kits} disabled={busy} onChange={v => { setKits(v); setTotal(null); }}/></div></div>
    {canShop && <div className="pp-price"><button type="button" className="button-secondary" disabled={busy || !lines.length || !!missing.length} onClick={() => void price()}>Check kit price</button>{total && renderPrice(total)}</div>}
    <button type="button" className="button-primary pp-add" disabled={busy || !lines.length || !!missing.length || blocked} onClick={() => { const ref = Math.random().toString(36).slice(2, 12).padEnd(8, "0"); void onAddMany(lines.map(l => ({product: l.m, quantity: l.q, bundle: {id: item.id, ref, name: `${item.name}${Number(kits) > 1 ? ` × ${kits}` : ""}`}}))); }}><ShoppingCart aria-hidden="true"/>Add kit to cart</button>
  </div>;
}

const toneOf = (a: StoreItem["availability"]) => a.can_order === false ? "danger" : /in_stock|available/.test(a.status) ? "success" : "warning";

export function ProductPage({slug, itemKey, initial = null, canShop, signedIn = false, busy, guestPriceText, showSku, showAvailability, reviews = true, wishIds = [], onToggleWish, onAdd, onAddMany, onEnquire, onSignIn, renderPrice, onError}: {
  slug: string; itemKey: string; initial?: StoreItem | null; canShop: boolean; busy: boolean; guestPriceText: string; showSku: boolean; showAvailability: boolean;
  onAdd: (product: StoreProduct, quantity: string) => Promise<void>; onAddMany: (lines: AddLine[]) => Promise<void>; onEnquire: (product: StoreProduct) => void; onSignIn: () => void;
  renderPrice: (price: PortalPrice) => ReactNode; onError: (e: unknown) => void;
  signedIn?: boolean; reviews?: boolean; wishIds?: string[]; onToggleWish?: (itemId: string) => void;
}) {
  const [item, setItem] = useState<StoreItem | null>(initial);
  const [missing, setMissing] = useState(false);
  const [picked, setPicked] = useState<Record<string, string>>(() => initial?.variants?.find(v => v.id === initial.selected_id)?.options || {});
  const [image, setImage] = useState(0);
  const [quantity, setQuantity] = useState("1");
  const [price, setPrice] = useState<PortalPrice | null>(null);
  const [tab, setTab] = useState<"details" | "specs" | "docs">("details");
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    let active = true;
    const load = initial && (initial.url_key === itemKey || initial.code.toLowerCase() === itemKey.toLowerCase()) ? Promise.resolve(initial) : api.storeItem(slug, itemKey);
    void load.then(r => {
      if (!active) return;
      setItem(r); setImage(0); setPrice(null); setQuantity("1");
      const chosen = r.variants?.find(v => v.id === r.selected_id);
      setPicked(chosen ? chosen.options : {});
      remember(slug, {url_key: r.url_key || itemKey, name: r.name, code: r.code, image: r.images[0]?.url || null, kind: r.kind, options_summary: r.options_summary});
      document.title = r.meta_title || r.name;
      let tag = document.querySelector<HTMLMetaElement>('meta[name="description"]');
      if (!tag) { tag = document.createElement("meta"); tag.name = "description"; document.head.appendChild(tag); }
      tag.content = r.meta_description || "";
    }).catch(e => { if (active) { if ((e as {status?: number}).status === 404) setMissing(true); else onError(e); } });
    return () => { active = false; };
  }, [slug, itemKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const variant: StoreVariant | undefined = useMemo(() => item?.variants?.find(v => item.attributes?.every(a => v.options[a.name] === picked[a.name])), [item, picked]);
  if (missing) return <section className="pp-missing"><Package aria-hidden="true"/><h1>Product not available</h1><p>It may have been removed or renamed.</p><Link className="button-primary" href={`/shop/${slug}`}>Back to the catalogue</Link></section>;
  if (!item) return <div className="pp-skeleton" aria-busy="true"><span/><span/></div>;

  const configurable = item.kind === "configurable";
  const wishlisted = wishIds.includes(item.id);
  const assembled = item.kind === "grouped" || item.kind === "bundle";
  const sellable: StoreProduct | null = configurable ? (variant ? {...item, id: variant.id, name: variant.name, code: variant.code, uom_id: variant.uom_id, uom_code: variant.uom_code, availability: variant.availability, images: variant.images, kind: "simple"} : null) : item;
  const images = (configurable && variant?.images.length ? variant.images : item.images);
  const shown = images[Math.min(image, images.length - 1)];
  const availability = sellable?.availability || item.availability;
  const exists = (name: string, value: string) => !!item.variants?.some(v => v.options[name] === value && Object.entries(picked).every(([k, val]) => k === name || v.options[k] === val));
  const step = (delta: number) => { const next = Math.max(1, (Number(quantity) || 0) + delta); setQuantity(String(next)); setPrice(null); };

  return <article className="pp">
    <nav className="pp-crumbs" aria-label="Breadcrumb"><Link href={`/shop/${slug}`}>Home</Link>{item.breadcrumb.map(c => <span key={c.id}><ChevronRight aria-hidden="true"/><Link href={`/shop/${slug}?category=${c.id}`}>{c.name}</Link></span>)}<span><ChevronRight aria-hidden="true"/><b>{item.name}</b></span></nav>

    <div className="pp-main">
      <div className="pp-gallery">
        <div className="pp-stage">{shown ? <img src={`/api${shown.url}`} alt={item.name}/> : <div className="pp-noimage"><ImageOff aria-hidden="true"/><span>{item.name.charAt(0)}</span></div>}
          <div className="pp-flags">{item.is_new && <span className="is-new"><Sparkles aria-hidden="true"/>New</span>}{item.featured && <span className="is-featured"><Star aria-hidden="true"/>Featured</span>}</div></div>
        {images.length > 1 && <div className="pp-thumbs">{images.map((im, i) => <button key={im.id} type="button" aria-label={`Image ${i + 1}`} aria-current={i === image} onClick={() => setImage(i)}><img src={`/api${im.url}`} alt=""/></button>)}</div>}
      </div>

      <div className="pp-info">
        {showSku && <small className="pp-sku">SKU {sellable?.code || item.code}{configurable && !variant ? " (choose options)" : ""}</small>}
        {item.brand && <span className="pp-brand">{item.brand}</span>}
        <div className="pp-title"><h1>{item.name}</h1>{onToggleWish && <button type="button" className={`pp-wish${wishlisted ? " is-on" : ""}`} aria-pressed={wishlisted} aria-label={wishlisted ? "Remove from wishlist" : "Save to wishlist"} title={wishlisted ? "Saved to your wishlist" : "Save to wishlist"} onClick={() => onToggleWish(item.id)}><Heart aria-hidden="true"/></button>}</div>
        {reviews && <div className="pp-rating">{item.rating?.count ? <RatingBadge rating={item.rating} href="#reviews"/> : <a href="#reviews">Be the first to review</a>}</div>}
        {(item.short_description || item.description) && <p className="pp-lead">{item.short_description || item.description.split(/\n\s*\n/)[0]}</p>}
        {showAvailability && !assembled && <span className={`shop-stock tone-${toneOf(availability)}`}>{availability.label}{availability.available_quantity ? ` · ${availability.available_quantity} ${sellable?.uom_code || item.uom_code}` : ""}</span>}

        {configurable && item.attributes?.map(a => <fieldset key={a.name} className="pp-option"><legend>{a.name}{picked[a.name] && <b>: {picked[a.name]}</b>}</legend>
          <div>{a.values.map(value => { const ok = exists(a.name, value); return <button key={value} type="button" aria-pressed={picked[a.name] === value} className={ok ? "" : "is-unavailable"} onClick={() => { setPicked({...picked, [a.name]: value}); setImage(0); setPrice(null); }}>{value}</button>; })}</div></fieldset>)}
        {configurable && !variant && <p className="pp-hint">This combination isn’t available. Choose another option.</p>}

        {assembled && <>{item.kind === "grouped" ? <GroupedBuy key={item.id} slug={slug} item={item} busy={busy} canShop={canShop} onAddMany={onAddMany}/> : <BundleBuy key={item.id} slug={slug} item={item} busy={busy} canShop={canShop} onAddMany={onAddMany} onError={onError} renderPrice={renderPrice}/>}
          {!canShop && <p className="pp-price">{guestPriceText} · <button type="button" className="button-text" onClick={onSignIn}>Sign in</button></p>}</>}
        {!assembled && <><div className="pp-buy">
          <div className="pp-qty"><span>Quantity ({sellable?.uom_code || item.uom_code})</span><div><button type="button" aria-label="Decrease quantity" onClick={() => step(-1)} disabled={busy}><Minus aria-hidden="true"/></button>
            <input aria-label="Quantity" inputMode="decimal" value={quantity} onChange={e => { setQuantity(e.target.value); setPrice(null); }} disabled={busy}/>
            <button type="button" aria-label="Increase quantity" onClick={() => step(1)} disabled={busy}><Plus aria-hidden="true"/></button></div></div>
          <button type="button" className="button-primary pp-add" disabled={busy || !sellable || availability.can_order === false} onClick={() => sellable && void onAdd(sellable, quantity)}><ShoppingCart aria-hidden="true"/>Add to cart</button>
        </div>
        <div className="pp-price">{canShop ? <><button type="button" className="button-secondary" disabled={busy || !sellable} onClick={() => sellable && void api.portalPrice({product_id: sellable.id, quantity, uom_id: sellable.uom_id}).then(setPrice).catch(onError)}>Check my price</button>{price && renderPrice(price)}</>
          : <p>{guestPriceText} · <button type="button" className="button-text" onClick={onSignIn}>Sign in</button></p>}</div></>}

        <ul className="pp-assure"><li><Truck aria-hidden="true"/>Delivery or pickup at checkout</li><li><ShieldCheck aria-hidden="true"/>Your agreed business prices and payment terms</li></ul>
        <div className="pp-actions">{canShop && sellable && <button type="button" className="button-text" onClick={() => onEnquire(sellable)}>Enquire about custom branding</button>}
          <button type="button" className="button-text" onClick={() => { void navigator.clipboard?.writeText(window.location.href).then(() => { setCopied(true); setTimeout(() => setCopied(false), 2000); }); }}>{copied ? <><Check aria-hidden="true"/>Link copied</> : <><Copy aria-hidden="true"/>Copy link</>}</button></div>
      </div>
    </div>

    <section className="pp-tabs">
      <div role="tablist" aria-label="Product information"><button role="tab" aria-selected={tab === "details"} onClick={() => setTab("details")}>Details</button><button role="tab" aria-selected={tab === "specs"} onClick={() => setTab("specs")}>Specifications</button>{!!item.documents?.length && <button role="tab" aria-selected={tab === "docs"} onClick={() => setTab("docs")}>Downloads ({item.documents.length})</button>}</div>
      {tab === "docs" ? <ul role="tabpanel" className="pp-docs">{item.documents?.map(d => <li key={d.id}><a href={`/api${d.url}`} target="_blank" rel="noopener noreferrer"><FileText aria-hidden="true"/><span><strong>{d.title}</strong><small>{DOC_LABEL[d.kind] || "Document"} · {d.filename} · {Math.max(1, Math.round(d.size_bytes / 1024))} KB</small></span><em><Download aria-hidden="true"/>Download</em></a></li>)}</ul>
        : tab === "details" ? <div role="tabpanel" className="pp-desc">{(item.description || item.short_description || "No further details.").split(/\n\s*\n/).map((p, i) => <p key={i}>{p}</p>)}</div>
        : <table role="tabpanel" className="pp-specs"><tbody>{item.specs.map((s, i) => <tr key={i}><th>{s.label}</th><td>{s.value}</td></tr>)}{configurable && variant && Object.entries(variant.options).map(([k, v]) => <tr key={k}><th>{k}</th><td>{v}</td></tr>)}</tbody></table>}
    </section>

    {reviews && <ProductReviews key={item.id} slug={slug} itemId={item.id} canShop={canShop} signedIn={signedIn} onSignIn={onSignIn}/>}

    {item.related.length > 0 && <Rail title="You may also need">{item.related.map(r => <MiniCard key={r.id} slug={slug} item={{url_key: r.url_key, code: r.code, name: r.name, image: r.images[0]?.url || null, badge: r.is_new ? "New" : undefined, sub: r.kind === "configurable" ? r.options_summary : r.availability.label}}/>)}</Rail>}
    <RecentlyViewed slug={slug} exclude={item.url_key}/>
  </article>;
}
