"use client";
/* Full-page product editor (Storefront › Products › Add/Edit). Saves the canonical Product Master record(s)
   plus storefront merchandising: type, attribute set, visibility, categories, images, related items, SEO, variants. */
import {useCallback, useEffect, useMemo, useState, type ReactNode} from "react";
import Link from "next/link";
import {useRouter} from "next/navigation";
import {AlertTriangle, Truck, Ruler, ArrowDown, ArrowLeft, ArrowUp, Boxes, CheckCircle2, ExternalLink, Eye, EyeOff, FileText, FolderPlus, ImagePlus, Layers, LayoutList, Package, PackagePlus, Plus, Save, Search, Sparkles, Star, Tags, Trash2, Upload, Wand2, Warehouse, Wrench, X} from "lucide-react";
import type {Lookup} from "@nexahoreca/api-client";
import {api} from "@/lib/api";
import {formatNumber} from "@/lib/format";
import {ReferenceInput} from "@/components/ui/reference-input";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {RelatedDocuments} from "@/components/documents/related-documents";
import {PurchaseInfo} from "./purchase-info";
import "./product-editor.css";

type Kind = "simple" | "virtual" | "configurable" | "grouped" | "bundle";
type Values = Record<string, unknown>;
type Spec = {label: string; value: string};
type Attribute = {name: string; values: string[]};
type Web = {url_key: string; visibility: string; short_description: string; extra_category_ids: string[]; related_ids: string[]; attribute_set: string; specs: Spec[];
  is_new: boolean; featured: boolean; meta_title: string; meta_description: string; options?: Record<string, string>; attributes?: Attribute[]; documents: Doc[];
  category_id?: string | null; subcategory_id?: string | null; items?: SetItem[]; bundle_options?: BundleOpt[]};
type Doc = {attachment_id: string; title: string; kind: string};
type FileRow = {attachment_id: string; product_id: string; filename: string; size_bytes: number; content_type: string};
type SetItem = {product_id: string; default_qty: string; qty_editable: boolean; is_default: boolean};
type BundleOpt = {title: string; input: "radio" | "select" | "checkbox" | "multi"; required: boolean; items: SetItem[]};
type SetOut = {kind: "grouped" | "bundle"; family: {id: string; code: string; name: string; description: string; version: number; is_active: boolean}; web: Web; files: FileRow[]; url_key: string; issues: Issue[]; redirect?: string};
type Img = {attachment_id: string; product_id: string; filename: string; is_published: boolean; version: number | null; sort_order: number};
type Issue = {code: string; label: string; blocking: boolean};
type Stock = {available: number; on_hand: number};
type Variant = {id?: string; version?: number; code: string; name?: string; options: Record<string, string>; standard_selling_price: string; standard_cost: string; is_active: boolean; images?: Img[]; stock?: Stock; issues?: Issue[]};
type SimpleOut = {kind: Kind; product: {id: string; values: Values}; web: Web; images: Img[]; stock: Stock; issues: Issue[]; url_key: string; redirect?: string};
type ConfigOut = {kind: "configurable"; family: {id: string; code: string; name: string; description: string; version: number}; web: Web; template: Values | null; variants: Variant[]; url_key: string};
type Meta = {attribute_sets: {key: string; label: string; fields: string[]}[]; visibility: {key: string; label: string}[]};

const EMPTY_WEB: Web = {url_key: "", visibility: "catalog_search", short_description: "", extra_category_ids: [], related_ids: [], attribute_set: "default", specs: [], is_new: false, featured: false, meta_title: "", meta_description: "", attributes: [], documents: [], items: [], bundle_options: [], category_id: null, subcategory_id: null};
const DOC_KINDS: [string, string][] = [["spec_sheet", "Spec sheet"], ["sds", "Safety data sheet"], ["manual", "Manual"], ["certificate", "Certificate"], ["brochure", "Brochure"], ["other", "Other"]];
const newItem = (): SetItem => ({product_id: "", default_qty: "1", qty_editable: true, is_default: false});
const slugify = (t: string) => t.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 110);
const TYPES: [Kind, string, string, typeof Package][] = [
  ["simple", "Simple product", "One physical item with its own SKU, price and stock.", Package],
  ["configurable", "Configurable product", "Options such as size or colour. Each combination is its own SKU with its own price and stock.", Layers],
  ["grouped", "Grouped product", "Several standalone products on one page (e.g. a café starter set). The customer sets each quantity; each is its own cart line.", LayoutList],
  ["bundle", "Bundle product", "Build-your-own kit from option groups. Price = the customer’s prices of the chosen components; the kit stays grouped in the cart.", PackagePlus],
  ["virtual", "Virtual product / service", "No shipping or stock, e.g. installation or maintenance. Not yet sellable in the storefront or on Sales Orders.", Wrench],
];

function Section({id, title, icon: Icon, hint, children, aside}: {id: string; title: string; icon: typeof Package; hint?: string; children: ReactNode; aside?: ReactNode}) {
  return <section className="pe-card" id={id}><header><h2><Icon aria-hidden="true"/>{title}</h2>{aside}</header>{hint && <p className="pe-hint">{hint}</p>}{children}</section>;
}
function Field({label, hint, children, wide, required}: {label: string; hint?: ReactNode; children: ReactNode; wide?: boolean; required?: boolean}) {
  return <div className={`pe-field${wide ? " is-wide" : ""}`}><span className="pe-label">{label}{required && <i aria-hidden="true"> *</i>}</span>{children}{hint && <small>{hint}</small>}</div>;
}
function Switch({label, hint, checked, onChange, disabled}: {label: string; hint?: string; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean}) {
  return <label className={`pe-switch${disabled ? " is-disabled" : ""}`}><input type="checkbox" role="switch" checked={checked} disabled={disabled} onChange={e => onChange(e.target.checked)}/><span aria-hidden="true"/><span><strong>{label}</strong>{hint && <small>{hint}</small>}</span></label>;
}

/** Upload, publish, order and remove images for one product record. */
function Images({productId, images, onChange, onError}: {productId: string; images: Img[]; onChange: () => Promise<void>; onError: (e: unknown) => void}) {
  const [busy, setBusy] = useState(false);
  async function run(work: () => Promise<void>) { setBusy(true); try { await work(); await onChange(); } catch (e) { onError(e); } finally { setBusy(false); } }
  const publish = (img: Img, is_published: boolean, sort_order = img.sort_order) => api.request("/commerce/admin/media", "POST", {command_id: crypto.randomUUID(), attachment_id: img.attachment_id, is_published, sort_order, version: img.version});
  async function upload(files: FileList | null) {
    if (!files?.length) return;
    await run(async () => {
      let order = images.length ? Math.max(...images.map(i => i.sort_order)) + 1 : 0;
      for (const file of Array.from(files)) {
        if (!/\.(png|jpe?g|webp)$/i.test(file.name)) throw new Error(`${file.name}: use PNG, JPEG or WEBP images.`);
        const data = new FormData(); data.append("file", file);
        const saved = await api.request<{id: string}>(`/masters/products/${productId}/files`, "POST", data);
        await api.request("/commerce/admin/media", "POST", {command_id: crypto.randomUUID(), attachment_id: saved.id, is_published: true, sort_order: order++, version: null});
      }
    });
  }
  const move = (i: number, d: number) => run(async () => { const a = images[i], b = images[i + d]; await publish(a, a.is_published, b.sort_order); await publish({...b}, b.is_published, a.sort_order === b.sort_order ? a.sort_order + d : a.sort_order); });
  return <div className="pe-images">
    <div className="pe-gallery">{images.map((img, i) => <figure key={img.attachment_id} className={img.is_published ? "" : "is-hidden"}>
      <img src={`/api/masters/products/${productId}/files/${img.attachment_id}`} alt={img.filename}/>
      {i === 0 && img.is_published && <span className="pe-main-badge">Main image</span>}
      <figcaption><span title={img.filename}>{img.filename}</span><div>
        <button type="button" aria-label="Move earlier" disabled={busy || i === 0} onClick={() => void move(i, -1)}><ArrowUp aria-hidden="true"/></button>
        <button type="button" aria-label="Move later" disabled={busy || i === images.length - 1} onClick={() => void move(i, 1)}><ArrowDown aria-hidden="true"/></button>
        <button type="button" aria-label={img.is_published ? "Hide from storefront" : "Show in storefront"} disabled={busy} onClick={() => void run(async () => { await publish(img, !img.is_published); })}>{img.is_published ? <Eye aria-hidden="true"/> : <EyeOff aria-hidden="true"/>}</button>
        <button type="button" aria-label="Delete image" disabled={busy} onClick={() => { if (confirm(`Delete ${img.filename}?`)) void run(async () => { await api.request(`/masters/products/${productId}/files/${img.attachment_id}`, "DELETE"); }); }}><Trash2 aria-hidden="true"/></button></div></figcaption>
    </figure>)}
      <label className={`pe-drop${busy ? " is-busy" : ""}`}><ImagePlus aria-hidden="true"/><strong>{busy ? "Uploading…" : "Add images"}</strong><small>PNG, JPEG or WEBP · up to 10 MB</small>
        <input type="file" accept="image/png,image/jpeg,image/webp" multiple disabled={busy} onChange={e => { void upload(e.target.files); e.target.value = ""; }}/></label>
    </div>
  </div>;
}

/** Publish PDF/text attachments as downloadable documents on the product page. */
function Documents({files, docs, uploadTo, onDocs, onUploaded, onError}: {files: FileRow[]; docs: Doc[]; uploadTo: string | null; onDocs: (d: Doc[]) => void; onUploaded: () => Promise<void>; onError: (e: unknown) => void}) {
  const [busy, setBusy] = useState(false);
  const listed = new Map(docs.map(d => [d.attachment_id, d]));
  async function upload(list: FileList | null) {
    if (!list?.length || !uploadTo) return;
    setBusy(true);
    try {
      const added: Doc[] = [];
      for (const file of Array.from(list)) {
        if (!/\.(pdf|txt)$/i.test(file.name)) throw new Error(`${file.name}: documents must be PDF or text.`);
        const data = new FormData(); data.append("file", file);
        const saved = await api.request<{id: string}>(`/masters/products/${uploadTo}/files`, "POST", data);
        added.push({attachment_id: saved.id, title: file.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " "), kind: "spec_sheet"});
      }
      await onUploaded(); onDocs([...docs, ...added]);
    } catch (e) { onError(e); } finally { setBusy(false); }
  }
  return <div className="pe-docs">
    {files.length ? <table className="pe-doc-table"><thead><tr><th>Show</th><th>File</th><th>Title shown to customers</th><th>Type</th></tr></thead><tbody>{files.map(f => { const d = listed.get(f.attachment_id); return <tr key={f.attachment_id} className={d ? "" : "is-off"}>
      <td><input type="checkbox" aria-label={`Show ${f.filename} in the storefront`} checked={!!d} onChange={e => onDocs(e.target.checked ? [...docs, {attachment_id: f.attachment_id, title: f.filename.replace(/\.[^.]+$/, ""), kind: "spec_sheet"}] : docs.filter(x => x.attachment_id !== f.attachment_id))}/></td>
      <td><a href={`/api/masters/products/${f.product_id}/files/${f.attachment_id}`} target="_blank" rel="noopener noreferrer"><FileText aria-hidden="true"/>{f.filename}</a><small>{Math.max(1, Math.round(f.size_bytes / 1024))} KB</small></td>
      <td><input aria-label={`Title for ${f.filename}`} maxLength={120} disabled={!d} value={d?.title || ""} onChange={e => onDocs(docs.map(x => x.attachment_id === f.attachment_id ? {...x, title: e.target.value} : x))}/></td>
      <td><select aria-label={`Type of ${f.filename}`} disabled={!d} value={d?.kind || "spec_sheet"} onChange={e => onDocs(docs.map(x => x.attachment_id === f.attachment_id ? {...x, kind: e.target.value} : x))}>{DOC_KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></td>
    </tr>; })}</tbody></table> : <p className="pe-hint">No PDF or text documents yet.</p>}
    {uploadTo ? <label className="pe-upload"><Upload aria-hidden="true"/>{busy ? "Uploading…" : "Upload PDF documents"}<input type="file" accept="application/pdf,text/plain" multiple disabled={busy} onChange={e => { void upload(e.target.files); e.target.value = ""; }}/></label>
      : <p className="pe-hint">Upload documents on the component or variant products; they appear here to choose from.</p>}
    <p className="pe-hint">Only ticked documents can be downloaded from the storefront. Other attachments stay private. Save to apply.</p>
  </div>;
}

/** One row of a grouped/bundle member list. */
function ItemRow({item, onChange, onRemove, onMove, single, showDefault, first, last}: {item: SetItem; onChange: (i: SetItem) => void; onRemove: () => void; onMove: (d: number) => void; single?: boolean; showDefault?: boolean; first: boolean; last: boolean}) {
  return <div className="pe-item">
    <ReferenceInput label="Product" resource="products" value={item.product_id} onChange={v => onChange({...item, product_id: v ? String(v) : ""})}/>
    <input aria-label="Default quantity" inputMode="decimal" value={item.default_qty} onChange={e => onChange({...item, default_qty: e.target.value})}/>
    <label className="pe-mini-check"><input type="checkbox" checked={item.qty_editable} onChange={e => onChange({...item, qty_editable: e.target.checked})}/>Customer can change qty</label>
    {showDefault && <label className="pe-mini-check"><input type={single ? "radio" : "checkbox"} checked={item.is_default} onChange={e => onChange({...item, is_default: e.target.checked})}/>Default</label>}
    <div className="pe-item-tools"><button type="button" aria-label="Move up" disabled={first} onClick={() => onMove(-1)}><ArrowUp aria-hidden="true"/></button><button type="button" aria-label="Move down" disabled={last} onClick={() => onMove(1)}><ArrowDown aria-hidden="true"/></button><button type="button" aria-label="Remove" onClick={onRemove}><Trash2 aria-hidden="true"/></button></div>
  </div>;
}
const moved = <T,>(list: T[], i: number, d: number) => { const next = [...list]; [next[i], next[i + d]] = [next[i + d], next[i]]; return next; };

/** Opening stock / stock correction is an independently approved warehouse request. */
function StockPanel({productId, stock, onError}: {productId: string; stock: Stock; onError: (e: unknown) => void}) {
  const [bin, setBin] = useState(""); const [qty, setQty] = useState(""); const [busy, setBusy] = useState(false); const [done, setDone] = useState("");
  return <div className="pe-stock">
    <div className="pe-stock-kpis"><div><small>Available</small><strong>{formatNumber(stock.available)}</strong></div><div><small>On hand (available bins)</small><strong>{formatNumber(stock.on_hand)}</strong></div></div>
    <p className="pe-hint">Quantity is not typed onto the product: stock comes from warehouse receipts. For opening stock, request an adjustment below. It goes to <Link href="/approvals">Approvals</Link> for an independent approver.</p>
    <div className="pe-row">
      <Field label="Bin"><ReferenceInput label="Bin" resource="bins" value={bin} onChange={v => setBin(v ? String(v) : "")}/></Field>
      <Field label="Quantity to add (base UOM)"><input inputMode="decimal" value={qty} onChange={e => setQty(e.target.value)} placeholder="e.g. 500"/></Field>
    </div>
    <div className="pe-inline-actions"><button type="button" className="button-secondary" disabled={busy || !bin || !(Number(qty) > 0)} onClick={() => { setBusy(true); setDone(""); void api.request("/wms/adjustment", "POST", {command_id: crypto.randomUUID(), product_id: productId, bin_id: bin, bucket: "available", quantity_change: qty})
      .then(() => { setDone(`Opening stock of ${qty} requested. It is posted once approved in Approvals.`); setQty(""); }).catch(onError).finally(() => setBusy(false)); }}><Warehouse aria-hidden="true"/>Request opening stock</button>{done && <span className="pe-ok"><CheckCircle2 aria-hidden="true"/>{done}</span>}</div>
  </div>;
}

export function ProductEditor({productId, familyId, setId}: {productId?: string; familyId?: string; setId?: string}) {
  const router = useRouter();
  const editing = !!(productId || familyId || setId);
  const [kind, setKind] = useState<Kind>(familyId ? "configurable" : "simple");
  const [files, setFiles] = useState<FileRow[]>([]);
  const [kit, setKit] = useState<SetOut["family"] | null>(null);
  const [meta, setMeta] = useState<Meta | null>(null);
  const [values, setValues] = useState<Values | null>(null);
  const [web, setWeb] = useState<Web>(EMPTY_WEB);
  const [family, setFamily] = useState<ConfigOut["family"] | null>(null);
  const [variants, setVariants] = useState<Variant[]>([]);
  const [images, setImages] = useState<Img[]>([]);
  const [stock, setStock] = useState<Stock>({available: 0, on_hand: 0});
  const [issues, setIssues] = useState<Issue[]>([]);
  const [savedKey, setSavedKey] = useState("");
  const [storeSlug, setStoreSlug] = useState("");
  const [keyTouched, setKeyTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState("");
  const [fromSuggestion, setFromSuggestion] = useState<{id: string; site: string; url: string; image_prompt: string; written_by: string; has_picture: boolean} | null>(null);
  const [usePicture, setUsePicture] = useState(true);
  const [newCat, setNewCat] = useState<{name: string; parent: string} | null>(null);
  const [variantImages, setVariantImages] = useState<string | null>(null);
  const [newValue, setNewValue] = useState<Record<number, string>>({});
  const [from, setFrom] = useState("");
  useEffect(() => { const f = new URLSearchParams(window.location.search).get("from"); if (f === "masters") queueMicrotask(() => setFrom(f)); }, []);
  const back = from === "masters" ? {href: "/masters/products", label: "Master Data › Products"} : {href: "/commerce/products", label: "Products"};
  const keepFrom = from ? `${"?"}from=${from}` : "";

  const set = (patch: Values) => setValues(v => ({...(v || {}), ...patch}));
  const setW = (patch: Partial<Web>) => setWeb(w => ({...w, ...patch}));

  const applySet = useCallback((r: SetOut) => { setKind(r.kind); setKit(r.family); setWeb({...EMPTY_WEB, ...r.web}); setFiles(r.files); setIssues(r.issues); setSavedKey(r.url_key); setKeyTouched(true);
    setValues({name: r.family.name, description: r.family.description, is_active: r.family.is_active}); }, []);
  const applySimple = useCallback((r: SimpleOut & {files?: FileRow[]}) => { setFiles(r.files || []); setKind(r.kind); setValues(r.product.values); setWeb({...EMPTY_WEB, ...r.web}); setImages(r.images); setStock(r.stock); setIssues(r.issues); setSavedKey(r.url_key); setKeyTouched(true); }, []);
  const applyConfig = useCallback((r: ConfigOut & {files?: FileRow[]}) => { setFiles(r.files || []); setKind("configurable"); setFamily(r.family); setWeb({...EMPTY_WEB, ...r.web}); setVariants(r.variants.map(v => ({...v, standard_selling_price: String(v.standard_selling_price), standard_cost: String(v.standard_cost)})));
    setValues(r.template ? {...r.template, name: r.family.name, description: r.family.description} : null); setSavedKey(r.url_key); setKeyTouched(true); }, []);

  /** A competitor-watch draft (our own wording, facts only) prefills a new product. Nothing is saved until the user saves. */
  async function prefillFromSuggestion(id: string) {
    type S = {id: string; has_picture: boolean; status: string; draft: {name: string; short_description: string; description: string; category: string; specs: Spec[]; pack_size: string; image_prompt: string; written_by: string}; source: {site: string; url: string}};
    const s = await api.request<S>(`/competitor-watch/suggestions/${id}`);
    if (s.status !== "pending") { setNotice("This suggestion was already reviewed."); return; }
    const d = s.draft;
    let category: string | null = null;
    if (d.category) { const found = await api.request<Lookup[]>(`/masters/lookups/product-categories?q=${encodeURIComponent(d.category)}`).catch(() => []); category = found.find(c => (c.name || c.code).toLowerCase() === d.category.toLowerCase())?.id || null; }
    setValues(v => v ? {...v, name: d.name, description: d.description || "", ...(category ? {category_id: category} : {})} : v);
    setWeb(w => ({...w, short_description: d.short_description || "", specs: [...(d.pack_size ? [{label: "Pack size", value: d.pack_size}] : []), ...(d.specs || [])].slice(0, 30)}));
    setFromSuggestion({id: s.id, site: s.source.site, url: s.source.url, image_prompt: d.image_prompt || "", written_by: d.written_by, has_picture: s.has_picture});
  }

  const load = useCallback(async () => {
    if (productId) { const r = await api.request<SimpleOut>(`/commerce/admin/catalog/products/${productId}`); if (r.redirect) { router.replace(`/commerce/products/${r.redirect}`); return; } applySimple(r); }
    else if (familyId) { const r = await api.request<ConfigOut & {redirect?: string}>(`/commerce/admin/catalog/configurable/${familyId}`); if (r.redirect) { router.replace(`/commerce/products/${r.redirect}`); return; } applyConfig(r); }
    else if (setId) applySet(await api.request<SetOut>(`/commerce/admin/catalog/sets/${setId}`));
  }, [productId, familyId, setId, router, applySimple, applyConfig, applySet]);

  useEffect(() => {
    void api.request<Meta>("/commerce/admin/catalog/meta").then(setMeta).catch(setError);
    void api.request<{slug: string}>("/commerce/admin/settings").then(r => setStoreSlug(r.slug)).catch(() => undefined);
    if (editing) { queueMicrotask(() => void load().catch(setError)); return; }
    const type = new URLSearchParams(window.location.search).get("type");
    void api.request<Lookup[]>("/masters/lookups/uoms?q=").then(uoms => {
      const uom = uoms.find(u => /^(EA|PCS|NOS|PC)$/i.test(u.code))?.id || uoms[0]?.id || null;
      setKind(type === "configurable" || type === "virtual" || type === "grouped" || type === "bundle" ? type : "simple");
      if (type === "grouped") setWeb(w => ({...w, items: [newItem(), newItem()]}));
      if (type === "bundle") setWeb(w => ({...w, bundle_options: [{title: "Choose a size", input: "radio", required: true, items: [newItem(), newItem()]}]}));
      setValues({name: "", code: "", description: "", is_active: true, item_type: type === "virtual" ? "service" : "stock_goods", in_catalogue: true, catalogue_status: "approved", sales_eligible: true, procurement_eligible: type !== "virtual",
        publish_to_ecommerce: type !== "virtual", standard_selling_price: "0", standard_cost: "0", gst_rate: "18", hsn_sac: "", brand: "", category_id: null, subcategory_id: null,
        uom_id: uom, purchase_uom_id: uom, sales_uom_id: uom, conversion_factor: "1", sales_conversion_factor: "1", commerce_policy: {out_of_stock: "inherit", backorder_lead_days: null}});
      const suggestion = new URLSearchParams(window.location.search).get("suggestion");
      if (suggestion && /^[0-9a-f-]{36}$/.test(suggestion)) void prefillFromSuggestion(suggestion).catch(setError);
    }).catch(setError);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const fields = meta?.attribute_sets.find(a => a.key === web.attribute_set)?.fields || [];
  useEffect(() => { // attribute set → make sure its fields exist as spec rows (kept when switching sets)
    if (!fields.length) return;
    queueMicrotask(() => setWeb(w => { const have = new Set(w.specs.map(s => s.label)); const add = fields.filter(f => !have.has(f)).map(label => ({label, value: ""})); return add.length ? {...w, specs: [...w.specs, ...add]} : w; }));
  }, [web.attribute_set, meta]); // eslint-disable-line react-hooks/exhaustive-deps

  const name = String(values?.name || "");
  const effectiveKey = keyTouched ? web.url_key : slugify(name);
  const attributes = useMemo(() => web.attributes || [], [web.attributes]);
  const combos = useMemo(() => attributes.filter(a => a.values.length).reduce<Record<string, string>[]>((acc, a) => acc.flatMap(c => a.values.map(v => ({...c, [a.name]: v}))), [{}]), [attributes]);
  const comboKey = (o: Record<string, string>) => attributes.map(a => o[a.name] || "").join("|");

  function generate() {
    const existing = new Map(variants.map(v => [comboKey(v.options), v]));
    const saved = variants.filter(v => v.id && !combos.some(o => comboKey(o) === comboKey(v.options)));
    setVariants([...saved, ...combos.map(o => existing.get(comboKey(o)) || {code: "", options: o, standard_selling_price: String(values?.standard_selling_price || "0"), standard_cost: String(values?.standard_cost || "0"), is_active: true})]);
  }

  async function save(andNew = false) {
    if (!values) return;
    setBusy(true); setError(null); setNotice("");
    try {
      const webBody: Web = {...web, url_key: effectiveKey};
      if (kind === "grouped" || kind === "bundle") {
        const {attributes: _a, options: _o, ...rest} = webBody; void _a; void _o;
        const clean = (list: SetItem[]) => list.filter(i => i.product_id).map(i => ({...i, default_qty: i.default_qty || "0"}));
        const body = {kind, family_code: kit?.code || String(values.family_code || ""), family_version: kit?.version ?? null, name, description: String(values.description || ""), is_active: values.is_active !== false,
          web: {...rest, items: kind === "grouped" ? clean(web.items || []) : [], bundle_options: kind === "bundle" ? (web.bundle_options || []).map(o => ({...o, items: clean(o.items)})).filter(o => o.items.length) : []}};
        const r = await api.request<SetOut>(kit ? `/commerce/admin/catalog/sets/${kit.id}` : "/commerce/admin/catalog/sets", kit ? "PUT" : "POST", body);
        if (andNew) { router.push(`/commerce/products/new?type=${kind}${from ? `&from=${from}` : ""}`); router.refresh(); return; }
        if (!kit) { router.replace(`/commerce/products/set/${r.family.id}${keepFrom}`); return; }
        applySet(r); setNotice("Saved.");
      } else if (kind === "configurable") {
        if (!variants.length) throw new Error("Add option values and generate the variants first.");
        const {attributes: attrs, options: _o, ...rest} = webBody; void _o;
        const template = Object.fromEntries(Object.entries(values).filter(([k]) => !["version", "family_id", "family_code", "code", "variant_description", "is_active", "standard_selling_price", "standard_cost"].includes(k)));
        const body = {family_code: family?.code || String(values.family_code || ""), family_version: family?.version ?? null, name, description: String(values.description || ""),
          template: {...template, item_type: "stock_goods"}, web: {...rest, attributes: attrs, configurable: true},
          variants: variants.map(v => ({id: v.id ?? null, version: v.version ?? null, code: v.code, options: v.options, standard_selling_price: v.standard_selling_price || "0", standard_cost: v.standard_cost || "0", is_active: v.is_active}))};
        const r = await api.request<ConfigOut>(family ? `/commerce/admin/catalog/configurable/${family.id}` : "/commerce/admin/catalog/configurable", family ? "PUT" : "POST", body);
        if (andNew) { router.push(`/commerce/products/new?type=configurable${from ? `&from=${from}` : ""}`); router.refresh(); return; }
        if (!family) { router.replace(`/commerce/products/configurable/${r.family.id}${keepFrom}`); return; }
        applyConfig(r); setNotice(`Saved ${r.variants.length} variants.`);
      } else {
        const {attributes: _a, ...rest} = webBody; void _a;
        const body = {type: kind, product: {...Object.fromEntries(Object.entries(values).filter(([k]) => k !== "family_code")), item_type: kind === "virtual" ? "service" : "stock_goods"}, web: rest};
        const id = productId || (values.id as string | undefined);
        const r = await api.request<SimpleOut>(productId ? `/commerce/admin/catalog/products/${productId}` : "/commerce/admin/catalog/products", productId ? "PUT" : "POST", body);
        if (andNew) { router.push(`/commerce/products/new?type=${kind}${from ? `&from=${from}` : ""}`); router.refresh(); return; }
        if (fromSuggestion) {
          if (fromSuggestion.has_picture && usePicture && !id) {
            try {   // the AI picture becomes the product's first (published) image, through the normal upload
              const blob = await (await fetch(`/api/competitor-watch/suggestions/${fromSuggestion.id}/picture`)).blob();
              const data = new FormData(); data.append("file", new File([blob], `${(values.name as string || "product").replace(/[^a-z0-9]+/gi, "-").slice(0, 60)}.png`, {type: "image/png"}));
              const saved = await api.request<{id: string}>(`/masters/products/${r.product.id}/files`, "POST", data);
              await api.request("/commerce/admin/media", "POST", {command_id: crypto.randomUUID(), attachment_id: saved.id, is_published: true, sort_order: 0, version: null});
            } catch { setNotice("Product saved, but the AI picture could not be attached. Add it under Images."); }
          }
          await api.request(`/competitor-watch/suggestions/${fromSuggestion.id}/review`, "POST", {status: "approved", product_id: r.product.id}).catch(() => undefined);
        }
        if (!id) { router.replace(`/commerce/products/${r.product.id}${keepFrom}`); return; }
        applySimple(r); setNotice("Product saved.");
      }
    } catch (e) { setError(e); window.scrollTo({top: 0, behavior: "smooth"}); } finally { setBusy(false); }
  }

  async function createCategory() {
    if (!newCat?.name.trim()) return;
    try {
      const c = await api.request<{id: string}>("/commerce/admin/catalog/categories", "POST", {name: newCat.name.trim(), parent_id: newCat.parent || null});
      if (!catValue("category_id")) { setCat("category_id", newCat.parent || c.id); setCat("subcategory_id", newCat.parent ? c.id : null); } else setW({extra_category_ids: [...web.extra_category_ids, c.id]});
      setNewCat(null); setNotice(`Category “${newCat.name.trim()}” created.`);
    } catch (e) { setError(e); }
  }

  if (!values) return <div className="pe-loading">{error ? <ErrorMessage error={error}/> : "Loading product…"}</div>;
  const isSet = kind === "grouped" || kind === "bundle";
  const live = editing && !issues.some(i => i.blocking) && kind !== "configurable";
  const items = web.items || []; const bundle = web.bundle_options || [];
  const setItems = (next: SetItem[]) => setW({items: next});
  const setOpt = (i: number, patch: Partial<BundleOpt>) => setW({bundle_options: bundle.map((o, j) => j === i ? {...o, ...patch} : o)});
  const catValue = (k: "category_id" | "subcategory_id") => isSet ? web[k] || null : values?.[k];
  const setCat = (k: "category_id" | "subcategory_id", v: unknown) => isSet ? setW({[k]: v ? String(v) : null}) : set({[k]: v || null});
  const policy = (values.commerce_policy || {out_of_stock: "inherit", backorder_lead_days: null}) as {out_of_stock: string; backorder_lead_days: number | null};
  const typeInfo = TYPES.find(t => t[0] === kind)!;

  return <div className="pe">
    <header className="pe-top">
      <div><Link className="pe-back" href={back.href}><ArrowLeft aria-hidden="true"/>{back.label}</Link>
        <h1>{editing ? name || "Product" : `New ${typeInfo[1].toLowerCase()}`}</h1>
        <p className="muted">{editing ? <>{kind === "configurable" ? `${family?.code} · ${variants.length} variants` : isSet ? `${kit?.code} · ${kind === "grouped" ? items.length : bundle.length} ${kind === "grouped" ? "items" : "options"}` : String(values.code)} · <span className={`pe-type kind-${kind}`}>{typeInfo[1]}</span></> : "Creates the canonical Product Master record used by Sales, Purchasing and the warehouse."}</p></div>
      <div className="pe-top-actions">{editing && storeSlug && savedKey && <a className="button-secondary" href={`/shop/${storeSlug}/p/${savedKey}`} target="_blank" rel="noopener noreferrer"><ExternalLink aria-hidden="true"/>View in store</a>}
        {!editing && <button type="button" className="button-secondary" disabled={busy} onClick={() => void save(true)}>Save & add another</button>}
        <button type="button" className="button-primary" disabled={busy} onClick={() => void save()}><Save aria-hidden="true"/>{busy ? "Saving…" : "Save"}</button></div>
    </header>
    <ErrorMessage error={error}/>{notice && <p role="status" className="success-notice">{notice}</p>}
    {fromSuggestion && <aside className="pe-suggestion" aria-label="Drafted from competitor watch"><strong>Drafted from competitor watch ({fromSuggestion.site})</strong>
      <p>{fromSuggestion.written_by === "ai" ? "The name and descriptions below were written in our own words from the competitor's facts. Check every claim, set your code, price and stock, then save." : "Only the facts were copied (AI drafting is not configured). Write the descriptions before saving."} Nothing is added to the Product Master until you save.</p>
      {fromSuggestion.has_picture && <div className="pe-suggestion-pic"><img src={`/api/competitor-watch/suggestions/${fromSuggestion.id}/picture`} alt="AI-generated product picture"/>
        <label><input type="checkbox" checked={usePicture} onChange={e => setUsePicture(e.target.checked)}/>Add this AI picture to the product when I save. <small>It was created from our own photo brief, not from the competitor&apos;s photos. Check it shows the product accurately.</small></label></div>}
      {fromSuggestion.image_prompt && !fromSuggestion.has_picture && <p><b>Photo brief:</b> {fromSuggestion.image_prompt} <small>Use it for your own photo or an image tool; never use the competitor&apos;s pictures.</small></p>}
      <a href={fromSuggestion.url} target="_blank" rel="noopener noreferrer nofollow">View the source listing</a></aside>}

    <div className="pe-layout">
      <div className="pe-main">
        {!editing && <Section id="type" title="Product type" icon={Boxes} hint="This decides how the product is sold and cannot be changed after creation.">
          <div className="pe-types">{TYPES.map(([key, label, text, Icon]) => <button key={key} type="button" aria-pressed={kind === key} onClick={() => { setKind(key); set({item_type: key === "virtual" ? "service" : "stock_goods", publish_to_ecommerce: key !== "virtual", procurement_eligible: key !== "virtual"}); }}>
            <Icon aria-hidden="true"/><strong>{label}</strong><small>{text}</small></button>)}</div>
        </Section>}

        <Section id="basics" title="Basics" icon={Package}>
          <div className="pe-grid">
            <Field label="Attribute set" hint="Decides which specification fields the product has." wide><select value={web.attribute_set} onChange={e => setW({attribute_set: e.target.value})}>{meta?.attribute_sets.map(a => <option key={a.key} value={a.key}>{a.label}</option>)}</select></Field>
            <Field label="Product name" required wide><input required maxLength={200} value={name} onChange={e => set({name: e.target.value})} placeholder="e.g. Ripple wall coffee cup"/></Field>
            {isSet ? <Field label="Code" hint={kit ? "Fixed after creation." : "Blank allocates one."}><input maxLength={60} disabled={!!kit} value={kit?.code || String(values.family_code || "")} onChange={e => set({family_code: e.target.value.toUpperCase()})}/></Field>
              : kind === "configurable"
              ? <Field label="Parent code" hint={family ? "Fixed after creation." : "Blank allocates one. Variant SKUs are built from it, e.g. CUP-250ML-BLACK."}><input maxLength={60} disabled={!!family} value={family?.code || String(values.family_code || "")} onChange={e => set({family_code: e.target.value.toUpperCase()})}/></Field>
              : <Field label="SKU" hint={editing ? "Fixed after creation." : "Up to 60 characters. Blank allocates the next PRD number."}><input maxLength={60} disabled={editing} value={String(values.code || "")} onChange={e => set({code: e.target.value.toUpperCase()})}/></Field>}
            {kind !== "configurable" && !isSet && <Field label="Price (₹, excl. GST)" hint="Standard selling price per base unit. Customer price lists override it."><input inputMode="decimal" value={String(values.standard_selling_price ?? "")} onChange={e => set({standard_selling_price: e.target.value})}/></Field>}
            {kind !== "configurable" && !isSet && <Field label="Cost (₹, excl. GST)" hint="Used for margin checks; never shown to customers."><input inputMode="decimal" value={String(values.standard_cost ?? "")} onChange={e => set({standard_cost: e.target.value})}/></Field>}
            {isSet && <p className="pe-hint is-wide">{kind === "grouped" ? "A grouped product has no price, unit or stock of its own: each member keeps its own." : "Dynamic pricing: the kit costs the customer’s agreed prices of the chosen components. Stock is checked per component."}</p>}
            {!isSet && <><Field label="GST rate (%)"><select value={String(Number(values.gst_rate ?? 18))} onChange={e => set({gst_rate: e.target.value})}>{["0", "5", "12", "18", "28"].map(r => <option key={r} value={r}>{r}%</option>)}</select></Field>
            <Field label="HSN / SAC"><input maxLength={20} value={String(values.hsn_sac || "")} onChange={e => set({hsn_sac: e.target.value})}/></Field>
            <Field label="Brand" hint={kind === "configurable" ? "Shared by every variant." : "Maker or brand name, if any."}><input maxLength={100} value={String(values.brand || "")} onChange={e => set({brand: e.target.value})} placeholder="e.g. Hindware"/></Field>
            <Field label="Base unit" required><ReferenceInput label="Base unit" resource="uoms" value={values.uom_id} onChange={v => set({uom_id: v, sales_uom_id: values.sales_uom_id || v, purchase_uom_id: values.purchase_uom_id || v})}/></Field>
            <Field label="Sales unit" required hint="The unit customers order in."><ReferenceInput label="Sales unit" resource="uoms" value={values.sales_uom_id} onChange={v => set({sales_uom_id: v})}/></Field>
            <Field label="Base units per sales unit"><input inputMode="decimal" value={String(values.sales_conversion_factor ?? "1")} onChange={e => set({sales_conversion_factor: e.target.value})}/></Field>
            {kind !== "virtual" && <><Field label="Purchase unit" required><ReferenceInput label="Purchase unit" resource="uoms" value={values.purchase_uom_id} onChange={v => set({purchase_uom_id: v})}/></Field>
              <Field label="Base units per purchase unit"><input inputMode="decimal" value={String(values.conversion_factor ?? "1")} onChange={e => set({conversion_factor: e.target.value})}/></Field></>}</>}
          </div>
        </Section>

        {kind === "configurable" && <Section id="configurations" title="Configurations" icon={Layers} hint="Add up to three options (e.g. Size, Colour), list their values, then generate one variant per combination. Variants are “Not visible individually”: customers pick them on the parent’s page.">
          <div className="pe-attrs">{attributes.map((a, i) => <div key={i} className="pe-attr">
            <input aria-label="Option name" placeholder="Option, e.g. Size" maxLength={40} value={a.name} onChange={e => { const next = [...attributes]; const old = a.name; next[i] = {...a, name: e.target.value}; setW({attributes: next}); setVariants(vs => vs.map(v => { const o = {...v.options}; if (old in o) { o[e.target.value] = o[old]; delete o[old]; } return {...v, options: o}; })); }}/>
            <div className="pe-values">{a.values.map(v => <span key={v} className="pe-chip">{v}<button type="button" aria-label={`Remove ${v}`} disabled={variants.some(x => x.id && x.options[a.name] === v)} title={variants.some(x => x.id && x.options[a.name] === v) ? "Used by a saved variant: disable that variant instead" : undefined} onClick={() => { const next = [...attributes]; next[i] = {...a, values: a.values.filter(x => x !== v)}; setW({attributes: next}); }}><X aria-hidden="true"/></button></span>)}
              <input aria-label={`Add ${a.name || "option"} value`} placeholder="Add value, press Enter" value={newValue[i] || ""} onChange={e => setNewValue({...newValue, [i]: e.target.value})}
                onKeyDown={e => { if (e.key === "Enter" || e.key === ",") { e.preventDefault(); const val = (newValue[i] || "").trim(); if (val && !a.values.some(x => x.toLowerCase() === val.toLowerCase())) { const next = [...attributes]; next[i] = {...a, values: [...a.values, val]}; setW({attributes: next}); } setNewValue({...newValue, [i]: ""}); } }}/></div>
            <button type="button" className="button-text" disabled={!!family && variants.some(v => v.id)} title={family ? "Options of saved variants cannot be removed" : undefined} onClick={() => setW({attributes: attributes.filter((_, j) => j !== i)})}>Remove</button>
          </div>)}
            {attributes.length < 3 && <div className="pe-inline-actions">{["Size", "Colour", "Pack size", "Material"].filter(n => !attributes.some(a => a.name === n)).slice(0, 3).map(n => <button key={n} type="button" className="button-secondary" onClick={() => setW({attributes: [...attributes, {name: n, values: []}]})}><Plus aria-hidden="true"/>{n}</button>)}
              <button type="button" className="button-text" onClick={() => setW({attributes: [...attributes, {name: "", values: []}]})}>Custom option</button></div>}
          </div>
          <div className="pe-inline-actions"><button type="button" className="button-primary" disabled={!combos.length || !attributes.every(a => a.name && a.values.length)} onClick={generate}><Wand2 aria-hidden="true"/>{variants.length ? "Update variants" : "Generate variants"} ({attributes.every(a => a.values.length) ? combos.length : 0})</button>
            <span className="pe-hint">Existing variants keep their SKU, price and stock; new combinations are added.</span></div>
          {variants.length > 0 && <div className="table-scroll"><table className="pe-variants">
            <thead><tr>{attributes.map(a => <th key={a.name}>{a.name}</th>)}<th>SKU</th><th className="is-num">Price ₹</th><th className="is-num">Cost ₹</th><th className="is-num">Stock</th><th>Images</th><th>Enabled</th></tr></thead>
            <tbody>{variants.map((v, i) => { const inCombos = combos.some(o => comboKey(o) === comboKey(v.options)); return <tr key={v.id || comboKey(v.options)} className={!inCombos ? "is-stale" : v.is_active ? "" : "is-off"}>
              {attributes.map(a => <td key={a.name}><span className="pe-opt">{v.options[a.name]}</span></td>)}
              <td>{v.id ? <code>{v.code}</code> : <input aria-label="Variant SKU" placeholder="Auto" maxLength={60} value={v.code} onChange={e => setVariants(vs => vs.map((x, j) => j === i ? {...x, code: e.target.value.toUpperCase()} : x))}/>}</td>
              <td className="is-num"><input aria-label="Variant price" inputMode="decimal" value={v.standard_selling_price} onChange={e => setVariants(vs => vs.map((x, j) => j === i ? {...x, standard_selling_price: e.target.value} : x))}/></td>
              <td className="is-num"><input aria-label="Variant cost" inputMode="decimal" value={v.standard_cost} onChange={e => setVariants(vs => vs.map((x, j) => j === i ? {...x, standard_cost: e.target.value} : x))}/></td>
              <td className="is-num">{v.stock ? formatNumber(v.stock.available) : "—"}</td>
              <td>{v.id ? <button type="button" className="button-text" aria-expanded={variantImages === v.id} onClick={() => setVariantImages(variantImages === v.id ? null : v.id!)}>{(v.images || []).filter(x => x.is_published).length} image(s)</button> : <span className="muted">After save</span>}</td>
              <td><input type="checkbox" aria-label="Variant enabled" checked={v.is_active} onChange={e => setVariants(vs => vs.map((x, j) => j === i ? {...x, is_active: e.target.checked} : x))}/>{!v.id && <button type="button" className="button-text" onClick={() => setVariants(vs => vs.filter((_, j) => j !== i))}>Drop</button>}</td>
            </tr>; })}</tbody></table></div>}
          {variants.length > 0 && <div className="pe-inline-actions"><button type="button" className="button-text" onClick={() => { const p = prompt("Set the price for all variants (₹)"); if (p && Number(p) >= 0) setVariants(vs => vs.map(v => ({...v, standard_selling_price: p}))); }}>Apply one price to all</button></div>}
          {variantImages && family && (() => { const v = variants.find(x => x.id === variantImages); return v ? <div className="pe-variant-images"><h3>Images for {v.code}</h3><Images productId={v.id!} images={v.images || []} onError={setError} onChange={load}/></div> : null; })()}
        </Section>}

        {kind === "grouped" && <Section id="members" title="Products in this group" icon={LayoutList} hint="Shown together on one page. The customer sets a quantity for each; each goes into the cart as its own line." aside={<button type="button" className="button-text" onClick={() => setItems([...items, newItem()])}><Plus aria-hidden="true"/>Add product</button>}>
          <div className="pe-items"><div className="pe-item pe-item-head"><span>Product</span><span>Suggested qty</span><span/><span/></div>
            {items.map((it, i) => <ItemRow key={i} item={it} first={i === 0} last={i === items.length - 1} onChange={next => setItems(items.map((x, j) => j === i ? next : x))} onRemove={() => setItems(items.filter((_, j) => j !== i))} onMove={d => setItems(moved(items, i, d))}/>)}</div>
        </Section>}

        {kind === "bundle" && <Section id="members" title="Bundle options" icon={PackagePlus} hint="Each option is a step the customer completes, e.g. “Cup size” (choose one) or “Extras” (choose any). Radio and drop-down allow one choice; checkboxes allow several." aside={<button type="button" className="button-text" onClick={() => setW({bundle_options: [...bundle, {title: "", input: "checkbox", required: false, items: [newItem()]}]})}><Plus aria-hidden="true"/>Add option</button>}>
          <div className="pe-bundle">{bundle.map((o, i) => { const single = o.input === "radio" || o.input === "select"; return <div key={i} className="pe-bundle-opt">
            <div className="pe-bundle-head"><input aria-label="Option title" placeholder="Option title, e.g. Cup size" maxLength={80} value={o.title} onChange={e => setOpt(i, {title: e.target.value})}/>
              <select aria-label="Input type" value={o.input} onChange={e => setOpt(i, {input: e.target.value as BundleOpt["input"], items: (e.target.value === "radio" || e.target.value === "select") ? o.items.map((x, j) => ({...x, is_default: x.is_default && o.items.findIndex(y => y.is_default) === j})) : o.items})}><option value="radio">Radio buttons (one)</option><option value="select">Drop-down (one)</option><option value="checkbox">Checkboxes (any)</option><option value="multi">Multiple select (any)</option></select>
              <label className="pe-mini-check"><input type="checkbox" checked={o.required} onChange={e => setOpt(i, {required: e.target.checked})}/>Required</label>
              <div className="pe-item-tools"><button type="button" aria-label="Move option up" disabled={i === 0} onClick={() => setW({bundle_options: moved(bundle, i, -1)})}><ArrowUp aria-hidden="true"/></button><button type="button" aria-label="Move option down" disabled={i === bundle.length - 1} onClick={() => setW({bundle_options: moved(bundle, i, 1)})}><ArrowDown aria-hidden="true"/></button><button type="button" aria-label="Remove option" onClick={() => setW({bundle_options: bundle.filter((_, j) => j !== i)})}><Trash2 aria-hidden="true"/></button></div></div>
            <div className="pe-items">{o.items.map((it, k) => <ItemRow key={k} item={it} single={single} showDefault first={k === 0} last={k === o.items.length - 1}
              onChange={next => setOpt(i, {items: o.items.map((x, j) => j === k ? next : single && next.is_default ? {...x, is_default: false} : x)})} onRemove={() => setOpt(i, {items: o.items.filter((_, j) => j !== k)})} onMove={d => setOpt(i, {items: moved(o.items, k, d)})}/>)}</div>
            <button type="button" className="button-text" onClick={() => setOpt(i, {items: [...o.items, newItem()]})}><Plus aria-hidden="true"/>Add product to this option</button>
          </div>; })}</div>
        </Section>}

        <Section id="content" title="Content" icon={Tags}>
          <div className="pe-grid">
            <Field label="Short description" hint={`Shown on product cards and at the top of the product page · ${web.short_description.length}/500`} wide><textarea rows={2} maxLength={500} value={web.short_description} onChange={e => setW({short_description: e.target.value})}/></Field>
            <Field label="Description" hint="Full details on the product page. Blank lines start a new paragraph." wide><textarea rows={7} maxLength={5000} value={String(values.description || "")} onChange={e => set({description: e.target.value})}/></Field>
          </div>
        </Section>

        <Section id="specs" title="Specifications" icon={Sparkles} hint="Shown in the Specifications tab. Empty rows are not shown to customers." aside={<button type="button" className="button-text" onClick={() => setW({specs: [...web.specs, {label: "", value: ""}]})}><Plus aria-hidden="true"/>Add row</button>}>
          {web.specs.length ? <div className="pe-specs">{web.specs.map((s, i) => <div key={i} className="pe-spec">
            <input aria-label="Specification name" placeholder="Name" maxLength={60} value={s.label} onChange={e => setW({specs: web.specs.map((x, j) => j === i ? {...x, label: e.target.value} : x)})}/>
            <input aria-label={`${s.label || "Specification"} value`} placeholder="Value" maxLength={300} value={s.value} onChange={e => setW({specs: web.specs.map((x, j) => j === i ? {...x, value: e.target.value} : x)})}/>
            <button type="button" aria-label="Remove row" onClick={() => setW({specs: web.specs.filter((_, j) => j !== i)})}><Trash2 aria-hidden="true"/></button></div>)}</div>
            : <p className="pe-hint">Choose an attribute set above, or add rows yourself.</p>}
        </Section>

        <Section id="images" title="Images" icon={ImagePlus} hint={isSet ? "Uses the images of the member products: the first member with a photo becomes the main image." : kind === "configurable" ? "Each variant has its own images: open “Images” in the variants table. The parent card uses the first variant that has one." : "The first visible image is the main image on cards and the product page."}>
          {kind === "configurable" || isSet ? null : productId ? <Images productId={productId} images={images} onError={setError} onChange={load}/> : <p className="pe-hint pe-after-save">Save the product first, then add images here.</p>}
        </Section>

        <Section id="related" title="Related products" icon={Layers} hint="Shown as “You may also need” on the product page. Blank fills the row with products from the same category.">
          <ReferenceInput label="Related products" resource="products" multiple value={web.related_ids} onChange={v => setW({related_ids: Array.isArray(v) ? v.map(String) : v ? [String(v)] : []})}/>
        </Section>

        {kind !== "virtual" && <Section id="documents" title="Downloadable documents" icon={FileText} hint="Spec sheets, safety data sheets, manuals and certificates shown in a Downloads tab on the product page.">
          {editing ? <Documents files={files} docs={web.documents || []} uploadTo={productId || null} onDocs={d => setW({documents: d})} onUploaded={load} onError={setError}/>
            : <p className="pe-hint pe-after-save">Save the product first, then upload documents here.</p>}
        </Section>}

        <Section id="seo" title="Search engine optimisation" icon={Search}>
          <div className="pe-grid">
            <Field label="URL key" wide hint={<>Lower case, hyphens between words. Page address: <code>/shop/{storeSlug || "…"}/p/{effectiveKey || "…"}</code></>}>
              <input maxLength={120} pattern="[a-z0-9]+(-[a-z0-9]+)*" value={effectiveKey} onChange={e => { setKeyTouched(true); setW({url_key: e.target.value.toLowerCase().replace(/\s+/g, "-")}); }}/></Field>
            <Field label="Meta title" hint={`${web.meta_title.length}/70 · blank uses the product name`} wide><input maxLength={70} value={web.meta_title} onChange={e => setW({meta_title: e.target.value})}/></Field>
            <Field label="Meta description" hint={`${web.meta_description.length}/160`} wide><textarea rows={2} maxLength={160} value={web.meta_description} onChange={e => setW({meta_description: e.target.value})}/></Field>
          </div>
        </Section>

        {kind === "simple" && productId && <Section id="stock" title="Quantity & stock" icon={Warehouse}><StockPanel productId={productId} stock={stock} onError={setError}/></Section>}

        {!isSet && <Section id="purchasing" title="Purchasing & replenishment" icon={Truck} hint="Used by Procurement and the warehouse to reorder this item.">
          <div className="pe-grid">
            <Field label="Preferred supplier"><ReferenceInput label="Preferred supplier" resource="suppliers" value={values.preferred_supplier_id} onChange={v => set({preferred_supplier_id: v || null})}/></Field>
            <Field label="Buyer"><ReferenceInput label="Buyer" resource="users" value={values.buyer_id} onChange={v => set({buyer_id: v || null})}/></Field>
            <Field label="Lead time (days)"><input type="number" min={0} max={3650} value={String(values.lead_time_days ?? 0)} onChange={e => set({lead_time_days: Number(e.target.value) || 0})}/></Field>
            <Field label="Minimum purchase (purchase units)"><input inputMode="decimal" value={String(values.minimum_purchase ?? "1")} onChange={e => set({minimum_purchase: e.target.value})}/></Field>
            <Field label="Purchase pack (round up to)"><input inputMode="decimal" value={String(values.purchase_pack ?? "1")} onChange={e => set({purchase_pack: e.target.value})}/></Field>
            {kind !== "virtual" && <><Field label="Reorder level (base units)"><input inputMode="decimal" value={String(values.reorder_level ?? "0")} onChange={e => set({reorder_level: e.target.value})}/></Field>
              <Field label="Safety stock (base units)"><input inputMode="decimal" value={String(values.safety_stock ?? "0")} onChange={e => set({safety_stock: e.target.value})}/></Field>
              <Field label="Order-up-to target (base units)" hint="Must exceed reorder level and safety stock when automatic replenishment is on."><input inputMode="decimal" value={String(values.target_stock ?? "0")} onChange={e => set({target_stock: e.target.value})}/></Field></>}
            <div className="pe-field is-wide pe-checks">{kind !== "virtual" && <Switch label="Automatic replenishment" hint="Raises purchase requirements when stock falls below the reorder level." checked={!!values.auto_replenish} onChange={v => set({auto_replenish: v})}/>}
              <Switch label="Supplier required on purchases" checked={!!values.supplier_required} onChange={v => set({supplier_required: v})}/></div>
          </div>
        </Section>}

        {kind !== "virtual" && !isSet && <Section id="storage" title="Storage & handling" icon={Ruler} hint="Per base unit. Used for warehouse space planning.">
          {(() => { const sp = (values.storage_profile || {}) as Record<string, unknown>; const setSp = (patch: Record<string, unknown>) => set({storage_profile: {...sp, ...patch}}); const num = (v: string) => v === "" ? null : v;
            return <div className="pe-grid">
              <Field label="Weight (kg)"><input inputMode="decimal" value={String(sp.weight_kg ?? "")} onChange={e => setSp({weight_kg: num(e.target.value)})}/></Field>
              <Field label="Volume (m³)"><input inputMode="decimal" value={String(sp.volume_m3 ?? "")} onChange={e => setSp({volume_m3: num(e.target.value)})}/></Field>
              <Field label="Carton positions"><input inputMode="decimal" value={String(sp.carton_positions ?? "")} onChange={e => setSp({carton_positions: num(e.target.value)})}/></Field>
              <Field label="Pallet positions"><input inputMode="decimal" value={String(sp.pallet_positions ?? "")} onChange={e => setSp({pallet_positions: num(e.target.value)})}/></Field>
              <Field label="Segregation" hint="e.g. Food grade, Chemicals, Flammable" wide><input maxLength={80} value={String(sp.segregation ?? "")} onChange={e => setSp({segregation: e.target.value})}/></Field>
            </div>; })()}
        </Section>}

        {kind !== "virtual" && !isSet && <Section id="advanced" title="Advanced inventory & catalogue" icon={Boxes}>
          <div className="pe-grid">
            <Field label="When out of stock" hint="“Use store setting” follows Store settings › Stock & fulfilment."><select value={policy.out_of_stock} onChange={e => set({commerce_policy: {...policy, out_of_stock: e.target.value}})}><option value="inherit">Use store setting</option><option value="hide">Hide the product</option><option value="show_unavailable">Show as unavailable</option><option value="allow_backorder">Allow backorder</option></select></Field>
            <Field label="Backorder lead time (days)" hint="An estimate shown to customers."><input type="number" min={1} max={730} value={policy.backorder_lead_days ?? ""} onChange={e => set({commerce_policy: {...policy, backorder_lead_days: e.target.value ? Number(e.target.value) : null}})}/></Field>
            <Field label="Catalogue status"><select value={String(values.catalogue_status)} onChange={e => set({catalogue_status: e.target.value})}><option value="approved">Approved</option><option value="draft">Draft</option><option value="blocked">Blocked</option></select></Field>
            <div className="pe-field is-wide pe-checks"><Switch label="In catalogue" checked={!!values.in_catalogue} onChange={v => set({in_catalogue: v})}/><Switch label="Can be sold" checked={!!values.sales_eligible} onChange={v => set({sales_eligible: v})}/><Switch label="Can be purchased" checked={!!values.procurement_eligible} onChange={v => set({procurement_eligible: v})}/></div>
          </div>
        </Section>}
        {productId && <section className="pe-card" id="linked"><RelatedDocuments entity="product" id={productId}/></section>}
      </div>

      <aside className="pe-side">
        {editing && !isSet && <PurchaseInfo productIds={kind === "configurable" ? variants.map(v => v.id || "").filter(Boolean) : productId ? [productId] : []}/>}
        <section className="pe-card pe-status">
          <h2>Status</h2>
          {editing && kind !== "configurable" && <p className={`pe-live ${live ? "is-live" : "is-off"}`}>{live ? <><CheckCircle2 aria-hidden="true"/>Live in the storefront</> : <><AlertTriangle aria-hidden="true"/>Not live in the storefront</>}</p>}
          <Switch label="Enabled" hint="Disabled products can't be ordered anywhere." checked={!!values.is_active} onChange={v => set({is_active: v})}/>
          {!isSet && <Switch label="Publish to storefront" disabled={kind === "virtual"} hint={kind === "virtual" ? "Services can't be bought in the storefront." : undefined} checked={kind !== "virtual" && !!values.publish_to_ecommerce} onChange={v => set({publish_to_ecommerce: v})}/>}
          <Field label="Visibility"><select value={web.visibility} onChange={e => setW({visibility: e.target.value})}>{meta?.visibility.filter(v => kind === "configurable" || v.key !== "none" || web.visibility === "none").map(v => <option key={v.key} value={v.key}>{v.label}</option>)}</select></Field>
          <div className="pe-checks"><Switch label="Mark as New" checked={web.is_new} onChange={v => setW({is_new: v})}/><Switch label="Featured" checked={web.featured} onChange={v => setW({featured: v})}/></div>
          {issues.length > 0 && <ul className="pe-issues">{issues.map(i => <li key={i.code} className={i.blocking ? "is-block" : ""}>{i.blocking ? <AlertTriangle aria-hidden="true"/> : <Star aria-hidden="true"/>}{i.label}</li>)}</ul>}
        </section>

        <section className="pe-card">
          <h2>Categories</h2>
          <Field label="Category"><ReferenceInput label="Category" resource="product-categories" value={catValue("category_id")} onChange={v => setCat("category_id", v)}/></Field>
          <Field label="Sub-category"><ReferenceInput label="Sub-category" resource="product-categories" value={catValue("subcategory_id")} onChange={v => setCat("subcategory_id", v)}/></Field>
          <Field label="Also show in" hint="A product can sit in several categories."><ReferenceInput label="Additional categories" resource="product-categories" multiple value={web.extra_category_ids} onChange={v => setW({extra_category_ids: Array.isArray(v) ? v.map(String) : v ? [String(v)] : []})}/></Field>
          {newCat ? <div className="pe-newcat"><input autoFocus aria-label="New category name" placeholder="New category name" value={newCat.name} onChange={e => setNewCat({...newCat, name: e.target.value})} onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); void createCategory(); } }}/>
            <ReferenceInput label="Parent category (optional)" resource="product-categories" value={newCat.parent} onChange={v => setNewCat({...newCat, parent: v ? String(v) : ""})}/>
            <div className="pe-inline-actions"><button type="button" className="button-primary" disabled={!newCat.name.trim()} onClick={() => void createCategory()}>Create</button><button type="button" className="button-text" onClick={() => setNewCat(null)}>Cancel</button></div></div>
            : <button type="button" className="button-text pe-newcat-open" onClick={() => setNewCat({name: "", parent: ""})}><FolderPlus aria-hidden="true"/>New category</button>}
        </section>

        <nav className="pe-card pe-toc" aria-label="Sections">{[["basics", "Basics"], ...(kind === "configurable" ? [["configurations", "Configurations"]] : []), ...(isSet ? [["members", kind === "grouped" ? "Products" : "Bundle options"]] : []), ["content", "Content"], ["specs", "Specifications"], ["images", "Images"], ["related", "Related products"], ...(kind !== "virtual" ? [["documents", "Documents"]] : []), ["seo", "SEO"], ...(kind === "simple" && productId ? [["stock", "Quantity & stock"]] : []), ...(!isSet ? [["purchasing", "Purchasing"]] : []), ...(kind !== "virtual" && !isSet ? [["storage", "Storage"], ["advanced", "Advanced"]] : []), ...(productId ? [["linked", "Linked documents"]] : [])].map(([id, l]) => <a key={id} href={`#${id}`}>{l}</a>)}</nav>
      </aside>
    </div>
  </div>;
}
