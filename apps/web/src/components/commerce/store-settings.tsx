"use client";
/* Storefront administration › Store settings: one sectioned form over StoreInfo + StoreConfig, saved in one command. */
import {cloneElement, useId, useMemo, useState, type ReactElement, type ReactNode} from "react";
import type {LucideIcon} from "lucide-react";
import {Bell, Boxes, Check, FileText, Globe, Home, LayoutGrid, Mail, Megaphone, Palette, Plus, Save, ScrollText, Settings2, Share2, ShoppingCart, ToggleRight, Trash2} from "lucide-react";
import type {PaymentMethod, Schema, StoreAccent, StoreConfig, StoreFooter, StoreInfo, StoreOpening, StorePages} from "@nexahoreca/api-client";
import {ReferenceInput} from "@/components/ui/reference-input";
import {SchemaFields} from "@/components/masters/schema-form";
import "./store-accents.css";
import "./store-settings.css";

type Draft = StoreInfo & {config: StoreConfig};
const ACCENTS: [StoreAccent, string, string][] = [["teal", "Teal", "#167d88"], ["navy", "Navy", "#25508c"], ["green", "Green", "#1c7a4a"], ["burgundy", "Burgundy", "#922d46"], ["amber", "Amber", "#a16114"], ["violet", "Violet", "#6141c4"], ["slate", "Slate", "#44566c"]];
const SECTIONS: [string, string, LucideIcon, string][] = [
  ["general", "General", Settings2, "Code, title and whether the store is open"],
  ["branding", "Branding", Palette, "Colour, logo mark, tagline and footer"],
  ["announcement", "Announcement bar", Megaphone, "A message across the top of every page"],
  ["home", "Homepage", Home, "Hero, promotions, categories and selling points"],
  ["catalogue", "Catalogue", LayoutGrid, "Page size, sort order and what product cards show"],
  ["checkout", "Checkout", ShoppingCart, "Delivery methods, PO reference, lead time"],
  ["features", "Customer features", ToggleRight, "Turn customer tools on or off"],
  ["contact", "Contact", Mail, "How customers reach you"],
  ["policies", "Policies", ScrollText, "Terms, returns and privacy shown in the footer"],
  ["pages", "Pages", FileText, "About us, careers openings, customer care and FAQs"],
  ["footer", "Footer & social", Share2, "Help band, payment methods, app and social links"],
  ["seo", "Search & sharing", Globe, "Page title and description for search engines"],
  ["stock", "Stock & fulfilment", Boxes, "Unavailable items, warehouses, quantities"],
];
const fulfilmentSchema: Schema = {properties: {out_of_stock: {enum: ["hide", "show_unavailable", "allow_backorder"], label: "Unavailable item policy"}, warehouse_ids: {type: "array", items: {type: "string", format: "uuid"}, reference: "warehouses", multiple: true, label: "Eligible fulfilment warehouses (blank uses all active sites)"}, disclose_quantity: {type: "boolean", label: "Publish available quantity"}, fulfilment_policy: {enum: ["wait_complete"], label: "Order fulfilment policy"}}};

/** The hint is a description, not part of the field's name, so assistive technology (and tests) find the field by its label alone. */
function Field({label, hint, children, wide}: {label: string; hint?: string; children: ReactElement<{id?: string; "aria-describedby"?: string}>; wide?: boolean}) {
  const id = useId();
  return <div className={`sts-field${wide ? " is-wide" : ""}`}><label className="sts-label" htmlFor={id}>{label}</label>{cloneElement(children, {id, ...(hint ? {"aria-describedby": `${id}-hint`} : {})})}{hint && <small id={`${id}-hint`}>{hint}</small>}</div>;
}
function Toggle({label, hint, checked, onChange, disabled}: {label: string; hint?: string; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean}) {
  return <label className="sts-toggle"><input type="checkbox" role="switch" checked={checked} disabled={disabled} onChange={e => onChange(e.target.checked)}/><span className="sts-switch" aria-hidden="true"/><span><strong>{label}</strong>{hint && <small>{hint}</small>}</span></label>;
}
const count = (v: string, max: number) => `${v.length}/${max}`;
const EMPTY_FOOTER: StoreFooter = {help_band: true, help_heading: "We're always here to help", payment_methods: ["credit_account", "neft_rtgs", "upi"], app_ios_url: "", app_android_url: "", facebook: "", x: "", instagram: "", linkedin: "", youtube: ""};
const PAYMENTS: [PaymentMethod, string][] = [["credit_account", "Credit account"], ["neft_rtgs", "NEFT / RTGS"], ["upi", "UPI"], ["netbanking", "Net banking"], ["visa", "Visa"], ["mastercard", "Mastercard"], ["rupay", "RuPay"], ["amex", "American Express"], ["cheque", "Cheque"], ["cash", "Cash on delivery"]];
const EMPTY_PAGES: StorePages = {about_heading: "", about: "", show_careers: true, careers_intro: "", careers_email: "", openings: [], care_intro: "", faqs: []};
const newOpening = (): StoreOpening => ({title: "", department: "", location: "", employment_type: "full_time", experience: "", description: "", posted_on: new Date().toISOString().slice(0, 10), is_open: true});

export function StoreSettings({store, busy, onSave}: {store: StoreInfo; busy: boolean; onSave: (body: Draft) => void}) {
  const [draft, setDraft] = useState<Draft>(() => structuredClone(store) as Draft);
  const [section, setSection] = useState("general");
  const dirty = useMemo(() => JSON.stringify(draft) !== JSON.stringify(store), [draft, store]);
  const cfg = {...draft.config, pages: draft.config.pages || EMPTY_PAGES, footer: draft.config.footer || EMPTY_FOOTER};
  const ft = cfg.footer;
  const pg = cfg.pages;
  const setOpening = (i: number, patch: Partial<StoreOpening>) => set("pages", {openings: pg.openings.map((o, j) => j === i ? {...o, ...patch} : o)});
  const setFaq = (i: number, patch: Partial<{question: string; answer: string}>) => set("pages", {faqs: pg.faqs.map((f, j) => j === i ? {...f, ...patch} : f)});
  function set<K extends keyof StoreConfig>(group: K, patch: Partial<StoreConfig[K]>) { setDraft(d => ({...d, config: {...d.config, [group]: {...(d.config[group] || (group === "pages" ? EMPTY_PAGES : group === "footer" ? EMPTY_FOOTER : {})), ...patch}}})); }
  const usps = cfg.home.usps;
  const setUsp = (i: number, patch: Partial<{title: string; text: string}>) => set("home", {usps: usps.map((u, j) => j === i ? {...u, ...patch} : u)});
  const mark = (cfg.branding.mark || draft.title.charAt(0) || "N").toUpperCase();
  const current = SECTIONS.find(s => s[0] === section)!;

  return <form className="sts" onSubmit={e => { e.preventDefault(); onSave(draft); }}>
    <nav className="sts-nav" aria-label="Store settings sections">{SECTIONS.map(([key, label, Icon]) => <button key={key} type="button" aria-current={section === key ? "page" : undefined} onClick={() => setSection(key)}><Icon aria-hidden="true"/>{label}</button>)}</nav>

    <div className="sts-main">
      <header className="sts-head"><h2>{current[1]}</h2><p>{current[3]}</p></header>
      <fieldset className="sts-body" disabled={busy}>
        {section === "general" && <div className="sts-grid">
          <Field label="Storefront code" hint={`Customers open /shop/${draft.slug || "…"}`}><input required minLength={3} maxLength={60} pattern="[a-z0-9]+(-[a-z0-9]+)*" value={draft.slug} onChange={e => setDraft({...draft, slug: e.target.value.toLowerCase()})}/></Field>
          <Field label="Store title"><input required maxLength={200} value={draft.title} onChange={e => setDraft({...draft, title: e.target.value})}/></Field>
          <Field label="Introduction" hint={`Shown under the title on the homepage · ${count(draft.introduction, 2000)}`} wide><textarea rows={3} maxLength={2000} value={draft.introduction} onChange={e => setDraft({...draft, introduction: e.target.value})}/></Field>
          <div className="is-wide"><Toggle label="Storefront is open" hint="When off, the public link shows “not available” and checkout is blocked. Existing orders stay visible to customers." checked={!!draft.is_enabled} onChange={v => setDraft({...draft, is_enabled: v})}/></div>
        </div>}

        {section === "branding" && <div className="sts-grid">
          <div className="sts-field is-wide"><span className="sts-label">Accent colour</span>
            <div className="sts-swatches" role="radiogroup" aria-label="Accent colour">{ACCENTS.map(([key, label, hex]) => <button key={key} type="button" role="radio" aria-checked={cfg.branding.accent === key} className="sts-swatch" style={{background: hex}} onClick={() => set("branding", {accent: key})} title={label}>{cfg.branding.accent === key && <Check aria-hidden="true"/>}<span>{label}</span></button>)}</div>
            <small>Used for the navigation bar, buttons, links and highlights in the storefront.</small></div>
          <Field label="Logo mark" hint="1–2 letters in the logo square. Blank uses the first letter of the title."><input maxLength={2} value={cfg.branding.mark} onChange={e => set("branding", {mark: e.target.value})}/></Field>
          <Field label="Top bar tagline" hint={count(cfg.branding.tagline, 120)}><input maxLength={120} value={cfg.branding.tagline} onChange={e => set("branding", {tagline: e.target.value})}/></Field>
          <Field label="Footer text" hint={count(cfg.branding.footer_text, 300)} wide><textarea rows={2} maxLength={300} value={cfg.branding.footer_text} onChange={e => set("branding", {footer_text: e.target.value})}/></Field>
        </div>}

        {section === "announcement" && <div className="sts-grid">
          <div className="is-wide"><Toggle label="Show announcement bar" hint="For delivery cut-offs, holiday closures, new ranges or offers." checked={cfg.announcement.enabled} onChange={v => set("announcement", {enabled: v})}/></div>
          <Field label="Message" hint={count(cfg.announcement.text, 200)} wide><input maxLength={200} required={cfg.announcement.enabled} value={cfg.announcement.text} placeholder="e.g. Orders placed before 2 pm are dispatched the same day" onChange={e => set("announcement", {text: e.target.value})}/></Field>
          <Field label="Style"><select value={cfg.announcement.tone} onChange={e => set("announcement", {tone: e.target.value as StoreConfig["announcement"]["tone"]})}><option value="info">Information (accent colour)</option><option value="success">Good news (green)</option><option value="warning">Important (amber)</option></select></Field>
          <Field label="Link label (optional)"><input maxLength={40} value={cfg.announcement.link_label} placeholder="e.g. See delivery areas" onChange={e => set("announcement", {link_label: e.target.value})}/></Field>
          <Field label="Link address" hint="A page in this site (starting with /) or a full https:// address." wide><input maxLength={300} pattern="(/\S*|https://\S+)?" value={cfg.announcement.link_url} onChange={e => set("announcement", {link_url: e.target.value})}/></Field>
        </div>}

        {section === "home" && <div className="sts-grid">
          <div className="is-wide sts-subhead">Hero banner</div>
          <div className="is-wide"><Toggle label="Show hero banner" checked={cfg.home.show_hero} onChange={v => set("home", {show_hero: v})}/></div>
          <Field label="Small heading above the title"><input maxLength={80} value={cfg.home.hero_kicker} onChange={e => set("home", {hero_kicker: e.target.value})}/></Field>
          <Field label="Button label"><input maxLength={40} required value={cfg.home.cta_label} onChange={e => set("home", {cta_label: e.target.value})}/></Field>
          <Field label="Note under the introduction" wide><input maxLength={200} value={cfg.home.hero_note} onChange={e => set("home", {hero_note: e.target.value})}/></Field>
          <div className="is-wide"><Toggle label="Show promotion cards" hint="Custom packaging and reorder cards beside the hero." checked={cfg.home.show_promos} onChange={v => set("home", {show_promos: v})}/></div>
          <div className="is-wide sts-subhead">Shop by category</div>
          <div className="is-wide"><Toggle label="Show the category row" checked={cfg.home.show_categories} onChange={v => set("home", {show_categories: v})}/></div>
          <div className="sts-field is-wide"><span className="sts-label">Featured categories, in order</span>
            <ReferenceInput label="Featured categories" resource="product-categories" multiple value={cfg.home.featured_category_ids} onChange={v => set("home", {featured_category_ids: Array.isArray(v) ? v.map(String) : v ? [String(v)] : []})}/>
            <small>These appear first in the row and in the category picker. Leave blank to show all categories in their usual order.</small></div>
          <div className="is-wide sts-subhead">Selling points strip</div>
          <div className="is-wide"><Toggle label="Show selling points" checked={cfg.home.show_usps} onChange={v => set("home", {show_usps: v})}/></div>
          <div className="is-wide sts-usps">{usps.map((u, i) => <div key={i} className="sts-usp"><span className="sts-usp-n">{i + 1}</span>
            <input aria-label={`Selling point ${i + 1} title`} required maxLength={60} value={u.title} onChange={e => setUsp(i, {title: e.target.value})}/>
            <input aria-label={`Selling point ${i + 1} text`} maxLength={100} value={u.text} onChange={e => setUsp(i, {text: e.target.value})}/>
            <button type="button" className="button-text" disabled={usps.length <= 1} onClick={() => set("home", {usps: usps.filter((_, j) => j !== i)})}>Remove</button></div>)}
            {usps.length < 4 && <button type="button" className="button-secondary" onClick={() => set("home", {usps: [...usps, {title: "New selling point", text: ""}]})}>Add selling point</button>}</div>
        </div>}

        {section === "catalogue" && <div className="sts-grid">
          <Field label="Products per page"><select value={cfg.catalogue.page_size} onChange={e => set("catalogue", {page_size: Number(e.target.value) as StoreConfig["catalogue"]["page_size"]})}>{[12, 24, 36, 48].map(n => <option key={n} value={n}>{n}</option>)}</select></Field>
          <Field label="Default sort order"><select value={cfg.catalogue.sort} onChange={e => set("catalogue", {sort: e.target.value as StoreConfig["catalogue"]["sort"]})}><option value="name">Product name (A–Z)</option><option value="code">Product code / SKU</option><option value="newest">Newest first</option></select></Field>
          <div className="is-wide"><Toggle label="Show product code (SKU) on cards" checked={cfg.catalogue.show_sku} onChange={v => set("catalogue", {show_sku: v})}/></div>
          <div className="is-wide"><Toggle label="Show stock availability badges" hint="“In stock”, “On backorder” etc. on product cards." checked={cfg.catalogue.show_availability} onChange={v => set("catalogue", {show_availability: v})}/></div>
          <Field label="Price text for visitors who are not signed in" wide><input maxLength={80} value={cfg.catalogue.guest_price_text} onChange={e => set("catalogue", {guest_price_text: e.target.value})}/></Field>
        </div>}

        {section === "checkout" && <div className="sts-grid">
          <div className="sts-field is-wide"><span className="sts-label">Delivery methods offered</span><div className="sts-checks">{(["delivery", "pickup"] as const).map(m => <label key={m}><input type="checkbox" checked={cfg.checkout.delivery_methods.includes(m)} disabled={cfg.checkout.delivery_methods.length === 1 && cfg.checkout.delivery_methods.includes(m)} onChange={e => set("checkout", {delivery_methods: e.target.checked ? [...cfg.checkout.delivery_methods, m] : cfg.checkout.delivery_methods.filter(x => x !== m)})}/>{m === "delivery" ? "Delivery to the customer's address" : "Customer pickup"}</label>)}</div><small>At least one method must stay on.</small></div>
          <div className="is-wide"><Toggle label="Require a PO / reference number" checked={cfg.checkout.require_reference} onChange={v => set("checkout", {require_reference: v})}/></div>
          <Field label="Reference field label"><input required maxLength={40} value={cfg.checkout.reference_label} onChange={e => set("checkout", {reference_label: e.target.value})}/></Field>
          <Field label="Minimum lead time (days)" hint="Earliest requested delivery date = today + this many days. 0 allows today."><input type="number" min={0} max={60} value={cfg.checkout.min_lead_days} onChange={e => set("checkout", {min_lead_days: Math.max(0, Math.min(60, Number(e.target.value) || 0))})}/></Field>
          <div className="is-wide"><Toggle label="Allow order notes" checked={cfg.checkout.allow_notes} onChange={v => set("checkout", {allow_notes: v})}/></div>
          <Field label="Note shown at checkout" hint={`e.g. delivery days, cut-off times · ${count(cfg.checkout.checkout_note, 500)}`} wide><textarea rows={2} maxLength={500} value={cfg.checkout.checkout_note} onChange={e => set("checkout", {checkout_note: e.target.value})}/></Field>
        </div>}

        {section === "features" && <div className="sts-list">
          <Toggle label="Custom packaging enquiries" hint="Customers send artwork and quantities for a quotation." checked={cfg.features.packaging_enquiries} onChange={v => set("features", {packaging_enquiries: v})}/>
          <Toggle label="Reorder from order history" hint="One click copies a previous order into the cart." checked={cfg.features.reorder} onChange={v => set("features", {reorder: v})}/>
          <Toggle label="My auctions (customer-created auctions)" hint="Also needs the marketplace switch in the approved Auto-sourcing policy." checked={cfg.features.customer_auctions} onChange={v => set("features", {customer_auctions: v})}/>
          <Toggle label="Complaints & returns link" checked={cfg.features.support_link} onChange={v => set("features", {support_link: v})}/>
          <Toggle label="Supplier portal link" hint="Top bar, footer and About us link suppliers to their portal login (RFQs, purchase orders, invoices)." checked={cfg.features.supplier_auctions_link} onChange={v => set("features", {supplier_auctions_link: v})}/>
          <Toggle label="Ratings & reviews" hint="Signed-in customers can rate and review products. Staff can hide reviews under Store products › Reviews." checked={cfg.features.reviews !== false} onChange={v => set("features", {reviews: v})}/>
          <Toggle label="Wishlist" hint="Customers save products with the heart icon and find them under Wishlist." checked={cfg.features.wishlist !== false} onChange={v => set("features", {wishlist: v})}/>
        </div>}

        {section === "contact" && <div className="sts-grid">
          <Field label="Support email"><input type="email" maxLength={200} value={cfg.contact.email} onChange={e => set("contact", {email: e.target.value})}/></Field>
          <Field label="Phone"><input type="tel" maxLength={40} value={cfg.contact.phone} onChange={e => set("contact", {phone: e.target.value})}/></Field>
          <Field label="WhatsApp number" hint="With country code, e.g. +91 98450 12345. Adds a WhatsApp chat link."><input maxLength={40} pattern="\+?[0-9 ]{6,20}" value={cfg.contact.whatsapp} onChange={e => set("contact", {whatsapp: e.target.value})}/></Field>
          <Field label="Business hours"><input maxLength={120} value={cfg.contact.hours} placeholder="Mon–Sat, 9:00–18:00" onChange={e => set("contact", {hours: e.target.value})}/></Field>
          <Field label="Address" wide><textarea rows={2} maxLength={300} value={cfg.contact.address} onChange={e => set("contact", {address: e.target.value})}/></Field>
        </div>}

        {section === "policies" && <div className="sts-grid">
          {(["terms", "returns", "privacy"] as const).map(k => <Field key={k} wide label={k === "terms" ? "Terms of sale" : k === "returns" ? "Returns & refunds policy" : "Privacy notice"} hint={`Plain text; blank lines start a new paragraph. Blank hides the link. ${count(cfg.policies[k], 20000)}`}>
            <textarea rows={6} maxLength={20000} value={cfg.policies[k]} onChange={e => set("policies", {[k]: e.target.value})}/></Field>)}
        </div>}

        {section === "pages" && <div className="sts-grid">
          <h3 className="sts-sub is-wide">About us</h3>
          <Field label="Heading" hint="Blank uses “About {store title}”." wide><input maxLength={120} value={pg.about_heading} onChange={e => set("pages", {about_heading: e.target.value})}/></Field>
          <Field label="Story" hint={`Who you are, who you serve, where you deliver. Blank lines start a new paragraph. ${count(pg.about, 20000)}`} wide><textarea rows={6} maxLength={20000} value={pg.about} onChange={e => set("pages", {about: e.target.value})}/></Field>

          <h3 className="sts-sub is-wide">Careers</h3>
          <div className="is-wide"><Toggle label="Show the Careers page" hint="Adds Careers to the footer and the About us page." checked={pg.show_careers} onChange={v => set("pages", {show_careers: v})}/></div>
          <Field label="Introduction" wide><textarea rows={2} maxLength={4000} value={pg.careers_intro} onChange={e => set("pages", {careers_intro: e.target.value})}/></Field>
          <Field label="Applications email" hint="Apply buttons open an email to this address. Blank uses the support email."><input type="email" maxLength={200} value={pg.careers_email} onChange={e => set("pages", {careers_email: e.target.value})}/></Field>
          <div className="sts-rows is-wide">{pg.openings.map((o, i) => <fieldset key={i} className="sts-row-card"><legend>Opening {i + 1}{!o.is_open && " · closed"}</legend>
            <div className="sts-grid">
              <Field label="Job title"><input required maxLength={120} value={o.title} onChange={e => setOpening(i, {title: e.target.value})}/></Field>
              <Field label="Department"><input maxLength={80} placeholder="Sales, Warehouse…" value={o.department} onChange={e => setOpening(i, {department: e.target.value})}/></Field>
              <Field label="Location"><input maxLength={120} value={o.location} onChange={e => setOpening(i, {location: e.target.value})}/></Field>
              <Field label="Employment type"><select value={o.employment_type} onChange={e => setOpening(i, {employment_type: e.target.value as StoreOpening["employment_type"]})}><option value="full_time">Full time</option><option value="part_time">Part time</option><option value="contract">Contract</option><option value="internship">Internship</option></select></Field>
              <Field label="Experience"><input maxLength={80} placeholder="2–4 years" value={o.experience} onChange={e => setOpening(i, {experience: e.target.value})}/></Field>
              <Field label="Posted on"><input type="date" value={o.posted_on || ""} onChange={e => setOpening(i, {posted_on: e.target.value || null})}/></Field>
              <Field label="Description" hint={`Responsibilities, requirements, benefits. ${count(o.description, 4000)}`} wide><textarea rows={4} maxLength={4000} value={o.description} onChange={e => setOpening(i, {description: e.target.value})}/></Field>
              <div className="is-wide sts-row-foot"><Toggle label="Accepting applications" checked={o.is_open} onChange={v => setOpening(i, {is_open: v})}/><button type="button" className="button-text" onClick={() => set("pages", {openings: pg.openings.filter((_, j) => j !== i)})}><Trash2 aria-hidden="true"/>Remove opening</button></div>
            </div></fieldset>)}
            {pg.openings.length < 50 && <button type="button" className="button-secondary sts-add" onClick={() => set("pages", {openings: [...pg.openings, newOpening()]})}><Plus aria-hidden="true"/>Add opening</button>}</div>

          <h3 className="sts-sub is-wide">Customer care</h3>
          <Field label="Introduction" hint="Shown at the top of the Customer care page. Contact details come from the Contact section." wide><textarea rows={2} maxLength={2000} value={pg.care_intro} onChange={e => set("pages", {care_intro: e.target.value})}/></Field>
          <div className="sts-rows is-wide"><p className="sts-note">Frequently asked questions{pg.faqs.length ? "" : " — none yet, so four standard answers are shown."}</p>
            {pg.faqs.map((f, i) => <fieldset key={i} className="sts-row-card"><legend>Question {i + 1}</legend><div className="sts-grid">
              <Field label="Question" wide><input required maxLength={200} value={f.question} onChange={e => setFaq(i, {question: e.target.value})}/></Field>
              <Field label="Answer" wide><textarea required rows={3} maxLength={4000} value={f.answer} onChange={e => setFaq(i, {answer: e.target.value})}/></Field>
              <div className="is-wide sts-row-foot"><span/><button type="button" className="button-text" onClick={() => set("pages", {faqs: pg.faqs.filter((_, j) => j !== i)})}><Trash2 aria-hidden="true"/>Remove question</button></div></div></fieldset>)}
            {pg.faqs.length < 30 && <button type="button" className="button-secondary sts-add" onClick={() => set("pages", {faqs: [...pg.faqs, {question: "", answer: ""}]})}><Plus aria-hidden="true"/>Add question</button>}</div>
        </div>}

        {section === "footer" && <div className="sts-grid">
          <div className="is-wide"><Toggle label="Show the help band above the footer" hint="Help centre link plus the support email and phone from the Contact section." checked={ft.help_band} onChange={v => set("footer", {help_band: v})}/></div>
          <Field label="Help band heading" wide><input maxLength={80} value={ft.help_heading} onChange={e => set("footer", {help_heading: e.target.value})}/></Field>
          <fieldset className="sts-checks is-wide"><legend>Payment methods shown in the footer</legend>{PAYMENTS.map(([k, l]) => <label key={k}><input type="checkbox" checked={ft.payment_methods.includes(k)} onChange={e => set("footer", {payment_methods: e.target.checked ? [...ft.payment_methods, k] : ft.payment_methods.filter(x => x !== k)})}/>{l}</label>)}</fieldset>
          <h3 className="sts-sub is-wide">Mobile apps</h3>
          <Field label="App Store link" hint="https:// address. Blank hides the badge."><input type="url" pattern="https://.+" maxLength={300} value={ft.app_ios_url} onChange={e => set("footer", {app_ios_url: e.target.value.trim()})}/></Field>
          <Field label="Google Play link"><input type="url" pattern="https://.+" maxLength={300} value={ft.app_android_url} onChange={e => set("footer", {app_android_url: e.target.value.trim()})}/></Field>
          <h3 className="sts-sub is-wide">Social media</h3>
          {(["facebook", "x", "instagram", "linkedin", "youtube"] as const).map(k => <Field key={k} label={k === "x" ? "X (Twitter)" : k === "linkedin" ? "LinkedIn" : k === "youtube" ? "YouTube" : k.charAt(0).toUpperCase() + k.slice(1)}><input type="url" pattern="https://.+" maxLength={300} placeholder="https://" value={ft[k]} onChange={e => set("footer", {[k]: e.target.value.trim()})}/></Field>)}
        </div>}

        {section === "seo" && <div className="sts-grid">
          <Field label="Page title" hint={`Browser tab and search result title. Blank uses the store title. ${count(cfg.seo.meta_title, 70)}`} wide><input maxLength={70} value={cfg.seo.meta_title} onChange={e => set("seo", {meta_title: e.target.value})}/></Field>
          <Field label="Description" hint={`Search result snippet. ${count(cfg.seo.meta_description, 160)}`} wide><textarea rows={2} maxLength={160} value={cfg.seo.meta_description} onChange={e => set("seo", {meta_description: e.target.value})}/></Field>
          <div className="sts-serp is-wide" aria-label="Search result preview"><span>{typeof window !== "undefined" ? window.location.host : ""}/shop/{draft.slug}</span><strong>{cfg.seo.meta_title || draft.title}</strong><p>{cfg.seo.meta_description || draft.introduction}</p></div>
        </div>}

        {section === "stock" && <SchemaFields schema={fulfilmentSchema} value={(draft.fulfilment || {}) as Record<string, unknown>} onChange={v => setDraft({...draft, fulfilment: v as Draft["fulfilment"]})} disabled={busy}/>}
      </fieldset>
    </div>

    <aside className={`sts-preview accent-${cfg.branding.accent}`} aria-label="Preview">
      <span className="sts-preview-label"><Bell aria-hidden="true"/>Live preview</span>
      {cfg.announcement.enabled && cfg.announcement.text && <div className={`sts-pv-ann tone-${cfg.announcement.tone}`}>{cfg.announcement.text}{cfg.announcement.link_label && <u>{cfg.announcement.link_label}</u>}</div>}
      <div className="sts-pv-top">{cfg.branding.tagline}</div>
      <div className="sts-pv-head"><span className="sts-pv-mark">{mark}</span><span><b>{draft.title || "Store title"}</b><small>Business storefront</small></span></div>
      <div className="sts-pv-nav"><span>Catalogue</span><span>Cart</span>{cfg.features.reorder && <span>Orders</span>}</div>
      {cfg.home.show_hero && <div className="sts-pv-hero"><small>{cfg.home.hero_kicker}</small><b>{draft.title}</b><span className="sts-pv-cta">{cfg.home.cta_label}</span></div>}
      {cfg.home.show_usps && <ul className="sts-pv-usps">{usps.map((u, i) => <li key={i}>{u.title}</li>)}</ul>}
    </aside>

    <footer className="sts-save">
      <span>{dirty ? "You have unsaved changes." : "All changes saved."}</span>
      <button type="button" className="button-secondary" disabled={busy || !dirty} onClick={() => setDraft(structuredClone(store) as Draft)}>Discard</button>
      <button type="submit" className="button-primary" disabled={busy || !dirty}><Save aria-hidden="true"/>{busy ? "Saving…" : "Save store settings"}</button>
    </footer>
  </form>;
}
