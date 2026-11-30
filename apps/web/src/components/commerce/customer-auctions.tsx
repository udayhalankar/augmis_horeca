"use client";
/* Storefront: customers create their own reverse auctions (marketplace). Self-contained: remove this file,
   its CSS and the "My auctions" section in storefront.tsx to take the feature out of the storefront. */
import {useCallback, useEffect, useMemo, useState} from "react";
import Link from "next/link";
import {ArrowLeft, ArrowRight, Boxes, CheckCircle2, CreditCard, FileUp, Gavel, PackageSearch, Plus, Ruler, ShieldCheck, Truck, X} from "lucide-react";
import {api} from "@/lib/api";
import {formatDate, formatLocalTime, formatMoney} from "@/lib/format";
import {formatPostalAddress} from "@nexahoreca/shared";
import "./customer-auctions.css";

type Category = {id: string; name: string; parent_id: string | null};
type Options = {enabled: boolean; fee: string; fee_gst: string; deposit_percent: string; award_days: number; gateway_fee_percent: string; min_budget: string;
  step_percent: string; floor_percent: string; start_delay_minutes: number; durations: number[]; dimension_units: string[]; payment_provider: string;
  categories: Category[]; addresses: {id: string; label: string; address: Record<string, string>}[]; uoms: {id: string; code: string; name: string}[]};
type Product = {id: string; code: string; name: string; description: string; uom: string; list_price: string};
type Auction = {id: string; code: string; status: string; phase: string; version: number; category_path: string[]; item: Record<string, unknown> & {name?: string; kind?: string};
  quantity: string; uom: string; delivery_area: string; required_on: string; opens_at: string; closes_at: string; starting_price: string; step: string; floor: string;
  next_bid_at_most: string; notified_suppliers: number | null; fee: {amount: string; gst_included: string; status: string; provider: string; reference: string} | null;
  files: {id: string; filename: string}[]};

const LEVELS = ["Category", "Sub-category", "Product type", "Sub-type", "Variant"];
const STEPS = ["What you need", "Specification", "Delivery & terms", "Review & pay"];
const PHASE: Record<string, [string, string]> = {awaiting_fee: ["Awaiting fee", "warning"], upcoming: ["Opens soon", "info"], live: ["Live now", "live"],
  closed: ["Closed", "neutral"], cancelled: ["Cancelled", "neutral"]};
const n = (v: unknown) => Number(v) || 0;
const pad = (x: number) => String(x).padStart(2, "0");
function localInput(d: Date) { return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`; }
const blankCustom = {name: "", length: "", width: "", height: "", dimension_unit: "mm", weight: "", material: "", colour: "", finish: "", specifications: ""};

export function CustomerAuctions({slug}: {slug: string}) {
  const [options, setOptions] = useState<Options | null>(null);
  const [rows, setRows] = useState<Auction[]>([]);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try { const [o, r] = await Promise.all([api.request<Options>("/portal/marketplace/options"), api.request<{items: Auction[]}>("/portal/marketplace/requests")]); setOptions(o); setRows(r.items); setError(""); }
    catch (e) { setError((e as Error).message); }
  }, []);
  useEffect(() => { const t = setTimeout(() => void load(), 0); return () => clearTimeout(t); }, [load]);

  async function act(row: Auction, action: "pay" | "cancel") {
    setBusy(true); setError("");
    try { await api.request(`/portal/marketplace/requests/${row.id}/${action}`, "POST", {command_id: crypto.randomUUID(), version: row.version}); setNotice(action === "pay" ? `${row.code} is published. Suppliers have been notified.` : `${row.code} was cancelled.`); await load(); }
    catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }

  if (!options) return <section className="panel cax"><p className="muted">{error || "Loading customer auctions…"}</p></section>;
  if (!options.enabled) return <section className="panel cax">
    <header className="cax-head">
      <div><p className="eyebrow">Reverse auctions</p><h2>Create your own auction</h2><p>Describe what you need, set your budget and let qualified suppliers bid it down.</p></div>
      <button type="button" className="button-primary" disabled title="Customer auctions are not switched on for this storefront yet"><Plus aria-hidden="true"/>Create an auction</button>
    </header>
    <p className="cax-warn">Customer auctions are not switched on for this storefront yet, so you can&apos;t create one. Your account team can enable them.</p>
  </section>;
  if (creating) return <AuctionWizard options={options} onCancel={() => setCreating(false)} onDone={async (message) => { setCreating(false); setNotice(message); await load(); }}/>;

  return <section className="panel cax">
    <header className="cax-head">
      <div><p className="eyebrow">Reverse auctions</p><h2>My auctions</h2><p>Describe what you need, set your budget and let qualified suppliers bid it down. You buy directly from the supplier you award.</p></div>
      <button type="button" className="button-primary" onClick={() => setCreating(true)}><Plus aria-hidden="true"/>Create an auction</button>
    </header>
    <ul className="cax-facts">
      <li><CreditCard aria-hidden="true"/><span><strong>{formatMoney(options.fee)}</strong> platform fee to publish (incl. GST, non-refundable)</span></li>
      <li><ShieldCheck aria-hidden="true"/><span>Suppliers pay a <strong>{options.deposit_percent}% deposit</strong> to bid; your name stays private until award</span></li>
      <li><Gavel aria-hidden="true"/><span>Award within <strong>{options.award_days} days</strong> of closing</span></li>
    </ul>
    {error && <p role="alert" className="form-error">{error}</p>}{notice && <p role="status" className="shop-notice">{notice}</p>}
    {!rows.length && <div className="cax-empty"><Gavel aria-hidden="true"/><p>You haven&apos;t created an auction yet.</p></div>}
    <div className="cax-list">{rows.map(row => {
      const key = row.status === "published" ? row.phase : row.status; const [label, tone] = PHASE[key] || [key, "neutral"];
      return <article key={row.id} className={`cax-card tone-${tone}`}>
        <header><div><span className={`cax-badge tone-${tone}`}>{label}</span><h3>{row.item.name}</h3><small>{row.code} · {row.category_path.join(" › ")}{row.item.kind === "custom" ? " · Custom product" : ""}</small></div>
          <div className="cax-price"><span>Starting price</span><strong>{formatMoney(row.starting_price)}</strong><small>floor {formatMoney(row.floor)}</small></div></header>
        <dl>
          <div><dt>Quantity</dt><dd>{n(row.quantity).toLocaleString("en-IN")} {row.uom}</dd></div>
          <div><dt>Bidding</dt><dd>{formatLocalTime(row.opens_at)} → {formatLocalTime(row.closes_at)}</dd></div>
          <div><dt>Deliver to</dt><dd>{row.delivery_area} · by {formatDate(row.required_on)}</dd></div>
          <div><dt>Platform fee</dt><dd>{row.fee ? `${formatMoney(row.fee.amount)} · ${row.fee.status === "paid" ? "Paid" : row.fee.status}` : "None"}</dd></div>
        </dl>
        <footer>
          <p>{row.status === "published" ? `${row.notified_suppliers ?? 0} qualified supplier${row.notified_suppliers === 1 ? "" : "s"} notified.` : row.status === "awaiting_fee" ? "Pay the platform fee to publish this auction." : ""}</p>
          <div>{row.status === "awaiting_fee" && <><button className="button-secondary" disabled={busy} onClick={() => void act(row, "cancel")}>Cancel</button><button className="button-primary" disabled={busy} onClick={() => void act(row, "pay")}>Pay {formatMoney(row.fee?.amount || options.fee)} & publish</button></>}
            {row.status === "published" && <Link className="button-secondary" href={`/auction-board/${slug}`}>View on auction board</Link>}</div>
        </footer>
      </article>;
    })}</div>
  </section>;
}

function AuctionWizard({options, onCancel, onDone}: {options: Options; onCancel: () => void; onDone: (message: string) => Promise<void>}) {
  const [step, setStep] = useState(0);
  const [path, setPath] = useState<string[]>([]);
  const [kind, setKind] = useState<"catalogue" | "custom">("custom");
  const [products, setProducts] = useState<Product[] | null>(null);
  const [productId, setProductId] = useState("");
  const [notes, setNotes] = useState("");
  const [custom, setCustom] = useState(blankCustom);
  const [quantity, setQuantity] = useState("");
  const [uomId, setUomId] = useState(options.uoms.find(u => /^(EA|PCS|NOS)$/i.test(u.code))?.id || options.uoms[0]?.id || "");
  const [files, setFiles] = useState<File[]>([]);
  const [addressId, setAddressId] = useState(options.addresses[0]?.id || "billing");
  const [requiredOn, setRequiredOn] = useState("");
  const [budget, setBudget] = useState("");
  const [stepPct, setStepPct] = useState(String(options.step_percent));
  const [floorPct, setFloorPct] = useState(String(options.floor_percent));
  const [opensAt, setOpensAt] = useState(() => localInput(new Date(Date.now() + (options.start_delay_minutes + 20) * 60000)));
  const [duration, setDuration] = useState(60);
  const [agree, setAgree] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const children = useCallback((parent: string | null) => options.categories.filter(c => c.parent_id === parent), [options.categories]);
  const levels = useMemo(() => { const out: Category[][] = [children(null)]; for (const id of path) { const next = children(id); if (next.length) out.push(next); } return out; }, [path, children]);
  const leaf = path.length && !children(path[path.length - 1]).length ? path[path.length - 1] : "";
  const names = path.map(id => options.categories.find(c => c.id === id)?.name || "");
  const product = products?.find(p => p.id === productId);

  useEffect(() => {
    if (!leaf || kind !== "catalogue") return;
    let live = true;
    void api.request<{items: Product[]}>(`/portal/marketplace/products?category_id=${leaf}`).then(r => { if (live) setProducts(r.items); }).catch(e => { if (live) setError((e as Error).message); });
    return () => { live = false; };
  }, [leaf, kind]);

  const start = n(budget), stepValue = Math.max(0.01, Math.round(start * n(stepPct)) / 100), floorValue = Math.ceil(start * n(floorPct)) / 100;
  const deposit = start * n(options.deposit_percent) / 100;
  const closes = new Date(new Date(opensAt).getTime() + duration * 60000);
  const valid = [
    !!leaf,
    kind === "catalogue" ? !!productId && n(quantity) > 0 : custom.name.trim().length >= 3 && custom.specifications.trim().length >= 20 && n(quantity) > 0 && !!uomId,
    start >= n(options.min_budget) && !!requiredOn && new Date(requiredOn) > closes && n(stepPct) >= 0.5 && n(stepPct) <= 20 && n(floorPct) >= 10 && n(floorPct) <= 95,
    agree,
  ];
  function chooseLevel(level: number, id: string) { setPath([...path.slice(0, level), ...(id ? [id] : [])]); setProducts(null); setProductId(""); }
  function pickProduct(p: Product) { setProductId(p.id); if (!budget && n(p.list_price) && n(quantity)) setBudget(String(Math.round(n(p.list_price) * n(quantity)))); }

  async function submit() {
    setBusy(true); setError("");
    try {
      const body = {command_id: crypto.randomUUID(), category_id: leaf, product_id: kind === "catalogue" ? productId : null, specifications: kind === "catalogue" ? notes : "",
        custom: kind === "custom" ? {...custom, length: custom.length || null, width: custom.width || null, height: custom.height || null} : null,
        quantity, uom_id: kind === "custom" ? uomId : null, address_id: addressId, required_on: requiredOn, budget, step_percent: stepPct, floor_percent: floorPct,
        opens_at: new Date(opensAt).toISOString(), duration_minutes: duration};
      let row = await api.request<Auction>("/portal/marketplace/requests", "POST", body);
      for (const file of files) { const data = new FormData(); data.append("file", file); row = await api.request<Auction>(`/portal/marketplace/requests/${row.id}/files`, "POST", data); }
      if (row.status === "awaiting_fee") row = await api.request<Auction>(`/portal/marketplace/requests/${row.id}/pay`, "POST", {command_id: crypto.randomUUID(), version: row.version});
      await onDone(`${row.code} is published and ${row.notified_suppliers ?? 0} qualified supplier${row.notified_suppliers === 1 ? " was" : "s were"} notified.`);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }

  const address = options.addresses.find(a => a.id === addressId);
  return <section className="panel cax cax-wizard" aria-labelledby="cax-title">
    <header className="cax-head"><div><p className="eyebrow">New reverse auction</p><h2 id="cax-title">Create an auction</h2></div><button type="button" className="button-text" onClick={onCancel}><X aria-hidden="true"/>Close</button></header>
    <ol className="cax-steps">{STEPS.map((label, i) => <li key={label} className={i === step ? "is-current" : i < step ? "is-done" : ""}><span>{i < step ? <CheckCircle2 aria-hidden="true"/> : i + 1}</span>{label}</li>)}</ol>

    {step === 0 && <div className="cax-body">
      <h3><Boxes aria-hidden="true"/>Choose the category</h3>
      <div className="cax-cascade">{levels.map((items, level) => <label key={level}>{LEVELS[level] || `Level ${level + 1}`}
        <select value={path[level] || ""} onChange={e => chooseLevel(level, e.target.value)}><option value="">Select…</option>{items.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>)}</div>
      {names.length > 0 && <p className="cax-path">{names.join(" › ")}{!leaf && " — choose the next level"}</p>}
      <h3><PackageSearch aria-hidden="true"/>Catalogue or custom?</h3>
      <div className="cax-choice" role="radiogroup">
        <button type="button" role="radio" aria-checked={kind === "catalogue"} onClick={() => setKind("catalogue")}><PackageSearch aria-hidden="true"/><strong>A product from the catalogue</strong><span>Pick an existing item and let suppliers compete on price.</span></button>
        <button type="button" role="radio" aria-checked={kind === "custom"} onClick={() => setKind("custom")}><Ruler aria-hidden="true"/><strong>A custom product</strong><span>Give your own dimensions, material and specifications.</span></button>
      </div>
    </div>}

    {step === 1 && <div className="cax-body">
      {kind === "catalogue" ? <>
        <h3><PackageSearch aria-hidden="true"/>Choose the product</h3>
        {!products ? <p className="muted">Loading products…</p> : !products.length ? <p className="cax-warn">No catalogue products in {names.join(" › ")}. Go back and choose “A custom product”.</p> :
          <div className="cax-products">{products.map(p => <button type="button" key={p.id} aria-pressed={productId === p.id} onClick={() => pickProduct(p)}><strong>{p.name}</strong><small>{p.code} · {p.uom}</small>{n(p.list_price) > 0 && <span>List {formatMoney(p.list_price)} / {p.uom}</span>}</button>)}</div>}
        <div className="cax-grid"><label>Quantity{product && ` (${product.uom})`}<input inputMode="decimal" required value={quantity} onChange={e => setQuantity(e.target.value)}/></label>
          <label className="cax-wide">Notes for suppliers (optional)<textarea rows={3} maxLength={4000} value={notes} onChange={e => setNotes(e.target.value)}/></label></div>
      </> : <>
        <h3><Ruler aria-hidden="true"/>Describe your product</h3>
        <div className="cax-grid">
          <label className="cax-wide">Product name<input required maxLength={200} value={custom.name} onChange={e => setCustom({...custom, name: e.target.value})} placeholder="e.g. 8 oz double-wall kraft cup with logo"/></label>
          <fieldset className="cax-wide cax-dims"><legend>Dimensions (optional)</legend>
            {(["length", "width", "height"] as const).map(k => <label key={k}>{k[0].toUpperCase() + k.slice(1)}<input inputMode="decimal" value={custom[k]} onChange={e => setCustom({...custom, [k]: e.target.value})}/></label>)}
            <label>Unit<select value={custom.dimension_unit} onChange={e => setCustom({...custom, dimension_unit: e.target.value})}>{options.dimension_units.map(u => <option key={u}>{u}</option>)}</select></label>
          </fieldset>
          <label>Weight / capacity<input maxLength={60} value={custom.weight} onChange={e => setCustom({...custom, weight: e.target.value})} placeholder="e.g. 250 ml, 12 g"/></label>
          <label>Material<input maxLength={200} value={custom.material} onChange={e => setCustom({...custom, material: e.target.value})}/></label>
          <label>Colour<input maxLength={100} value={custom.colour} onChange={e => setCustom({...custom, colour: e.target.value})}/></label>
          <label>Finish / print<input maxLength={200} value={custom.finish} onChange={e => setCustom({...custom, finish: e.target.value})}/></label>
          <label className="cax-wide">Specifications<textarea rows={4} maxLength={4000} required value={custom.specifications} onChange={e => setCustom({...custom, specifications: e.target.value})} placeholder="Grade, certifications, packing, tolerances, branding…"/><small>{custom.specifications.trim().length < 20 ? `At least 20 characters (${custom.specifications.trim().length})` : "Suppliers see this exactly as written."}</small></label>
          <label>Quantity<input inputMode="decimal" required value={quantity} onChange={e => setQuantity(e.target.value)}/></label>
          <label>Unit<select value={uomId} onChange={e => setUomId(e.target.value)}>{options.uoms.map(u => <option key={u.id} value={u.id}>{u.code} · {u.name}</option>)}</select></label>
        </div>
      </>}
      <div className="cax-files"><label><FileUp aria-hidden="true"/><span><strong>Drawings or photos</strong><small>Up to 5 PNG, JPEG, WEBP or PDF files, 10 MB each</small></span>
        <input type="file" multiple accept=".pdf,.png,.jpg,.jpeg,.webp" onChange={e => setFiles([...files, ...Array.from(e.target.files || [])].slice(0, 5))}/></label>
        {files.length > 0 && <ul>{files.map((f, i) => <li key={i}>{f.name}<button type="button" aria-label={`Remove ${f.name}`} onClick={() => setFiles(files.filter((_, j) => j !== i))}><X aria-hidden="true"/></button></li>)}</ul>}</div>
    </div>}

    {step === 2 && <div className="cax-body">
      <h3><Truck aria-hidden="true"/>Delivery</h3>
      <div className="cax-grid">
        <label>Deliver to<select value={addressId} onChange={e => setAddressId(e.target.value)}>{options.addresses.map(a => <option key={a.id} value={a.id}>{a.label}</option>)}</select><small>{formatPostalAddress(address?.address)}</small></label>
        <label>Required by<input type="date" required value={requiredOn} min={localInput(closes).slice(0, 10)} onChange={e => setRequiredOn(e.target.value)}/><small>Must be after the auction closes.</small></label>
      </div>
      <h3><Gavel aria-hidden="true"/>Auction terms</h3>
      <div className="cax-grid">
        <label>Your budget = starting price (₹)<input inputMode="decimal" required value={budget} onChange={e => setBudget(e.target.value)}/><small>The most a supplier may bid for the whole quantity, excluding GST. Minimum {formatMoney(options.min_budget)}.</small></label>
        <label>Bid step (% of starting price)<input inputMode="decimal" value={stepPct} onChange={e => setStepPct(e.target.value)}/><small>0.5–20%. Standard {options.step_percent}%.</small></label>
        <label>Floor (% of starting price)<input inputMode="decimal" value={floorPct} onChange={e => setFloorPct(e.target.value)}/><small>10–95%. Standard {options.floor_percent}%.</small></label>
        <label>Bidding opens<input type="datetime-local" value={opensAt} onChange={e => setOpensAt(e.target.value)}/><small>Your local time. At least {options.start_delay_minutes} minutes after payment.</small></label>
        <label>Auction length<select value={duration} onChange={e => setDuration(Number(e.target.value))}>{options.durations.map(d => <option key={d} value={d}>{d < 60 ? `${d} minutes` : d < 1440 ? `${d / 60} hour${d === 60 ? "" : "s"}` : "1 day"}</option>)}</select><small>Closes {closes.toLocaleString("en-IN", {dateStyle: "medium", timeStyle: "short"})}.</small></label>
      </div>
      {start > 0 && <div className="cax-ladder" aria-label="How bidding will work">
        <div><span>Opens at</span><strong>{formatMoney(start)}</strong></div>
        <div><span>Each bid at least</span><strong>{formatMoney(stepValue)} lower</strong></div>
        <div><span>Lowest accepted bid</span><strong>{formatMoney(floorValue)}</strong></div>
        <div><span>Supplier deposit</span><strong>{formatMoney(deposit)}</strong></div>
      </div>}
    </div>}

    {step === 3 && <div className="cax-body">
      <h3><CheckCircle2 aria-hidden="true"/>Review</h3>
      <dl className="cax-review">
        <div><dt>Category</dt><dd>{names.join(" › ")}</dd></div>
        <div><dt>Item</dt><dd>{kind === "catalogue" ? product?.name : custom.name}{kind === "custom" && custom.length && ` · ${[custom.length, custom.width, custom.height].filter(Boolean).join(" × ")} ${custom.dimension_unit}`}</dd></div>
        <div><dt>Quantity</dt><dd>{quantity} {kind === "catalogue" ? product?.uom : options.uoms.find(u => u.id === uomId)?.code}</dd></div>
        <div><dt>Deliver to</dt><dd>{formatPostalAddress(address?.address)} · by {requiredOn && formatDate(requiredOn)}</dd></div>
        <div><dt>Bidding</dt><dd>{new Date(opensAt).toLocaleString("en-IN", {dateStyle: "medium", timeStyle: "short"})} for {duration} minutes</dd></div>
        <div><dt>Prices</dt><dd>Starts {formatMoney(start)} · step {formatMoney(stepValue)} · floor {formatMoney(floorValue)}</dd></div>
        {files.length > 0 && <div><dt>Attachments</dt><dd>{files.map(f => f.name).join(", ")}</dd></div>}
      </dl>
      <div className="cax-pay">
        <div><span>Platform fee</span><strong>{formatMoney(options.fee)}</strong><small>Includes GST {formatMoney(options.fee_gst)} · non-refundable · tax invoice issued</small></div>
        <ul><li>Suppliers pay a {options.deposit_percent}% deposit ({formatMoney(deposit)}) to bid. Losers are refunded less a {options.gateway_fee_percent}% gateway charge; the winner&apos;s deposit is held as security.</li>
          <li>Suppliers don&apos;t see your name until you award. You buy directly from the supplier you award, within {options.award_days} days of closing.</li></ul>
        {options.payment_provider === "simulator" && <p className="cax-warn">Test payments: no money is charged until online payments are switched on.</p>}
        <label className="checkbox-field"><input type="checkbox" checked={agree} onChange={e => setAgree(e.target.checked)}/>I accept the platform fee and the auction terms above.</label>
      </div>
    </div>}

    {error && <p role="alert" className="form-error">{error}</p>}
    <footer className="cax-nav">
      <button type="button" className="button-secondary" disabled={busy} onClick={() => step ? setStep(step - 1) : onCancel()}><ArrowLeft aria-hidden="true"/>{step ? "Back" : "Cancel"}</button>
      {step < 3 ? <button type="button" className="button-primary" disabled={!valid[step]} onClick={() => setStep(step + 1)}>Next<ArrowRight aria-hidden="true"/></button>
        : <button type="button" className="button-primary" disabled={busy || !valid.every(Boolean)} onClick={() => void submit()}><CreditCard aria-hidden="true"/>{busy ? "Publishing…" : `Pay ${formatMoney(options.fee)} & publish`}</button>}
    </footer>
  </section>;
}
