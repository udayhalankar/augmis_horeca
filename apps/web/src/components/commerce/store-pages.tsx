"use client";
/* Storefront information pages: About us, Careers, Customer care and Track your order.
   Content comes from the store settings (Store settings › Pages), with sensible defaults when blank. */
import {useState} from "react";
import Link from "next/link";
import {BadgeCheck, Briefcase, Building2, Check, ChevronDown, Clock, FileText, Gavel, Headset, LockKeyhole, Mail, MapPin, MessageCircle, Package, PackageCheck, Phone, RotateCcw, Search, ShieldCheck, Truck, Users} from "lucide-react";
import type {PortalOrder, StoreConfig, StoreOpening} from "@nexahoreca/api-client";
import {api} from "@/lib/api";
import {formatDate, formatMoney} from "@/lib/format";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {ServiceWorkspace} from "@/components/customer-service/workspace";
import {SessionProvider} from "@/components/session-provider";
import "./store-pages.css";


const paragraphs = (text: string) => text.split(/\n\s*\n/).map(p => p.trim()).filter(Boolean);
const EMPLOYMENT: Record<StoreOpening["employment_type"], string> = {full_time: "Full time", part_time: "Part time", contract: "Contract", internship: "Internship"};

type Common = {slug: string; storeName: string; introduction: string; conf?: StoreConfig};

function Hero({kicker, title, text, icon: Icon}: {kicker: string; title: string; text?: string; icon: typeof Building2}) {
  return <section className="sip-hero"><div><p className="sip-kicker">{kicker}</p><h1>{title}</h1>{text && <p>{text}</p>}</div><span className="sip-hero-icon" aria-hidden="true"><Icon/></span></section>;
}

export function AboutPage({slug, storeName, introduction, conf, auctionsLink}: Common & {auctionsLink: boolean}) {
  const pages = conf?.pages;
  const body = paragraphs(pages?.about || "");
  return <div className="sip">
    <Hero kicker="About us" title={pages?.about_heading || `About ${storeName}`} text={introduction || "Supplies for hotels, restaurants and cafés, with agreed business prices and account ordering."} icon={Building2}/>
    <div className="sip-split">
      <section className="sip-card sip-prose">{body.length ? body.map((p, i) => <p key={i}>{p}</p>) : <>
        <p>{storeName} supplies hotels, restaurants, cafés and caterers with the consumables, packaging and equipment they use every day.</p>
        <p>Business customers order online at their agreed prices and payment terms, and our team plans delivery from the nearest warehouse with stock.</p></>}
      </section>
      <aside className="sip-card"><h2>Why businesses order with us</h2><ul className="sip-ticks">
        <li><BadgeCheck aria-hidden="true"/><span><strong>Agreed prices</strong>Your contract prices appear in the cart once you sign in.</span></li>
        <li><ShieldCheck aria-hidden="true"/><span><strong>Account terms</strong>Order on credit within your approved limit.</span></li>
        <li><Truck aria-hidden="true"/><span><strong>Planned delivery</strong>Stock is checked across warehouses before we confirm.</span></li>
        <li><Headset aria-hidden="true"/><span><strong>A team that answers</strong>Customer care for orders, returns and complaints.</span></li></ul></aside>
    </div>
    <section className="sip-tiles" aria-label="More about us">
      <Link href={`/shop/${slug}`} className="sip-tile"><Package aria-hidden="true"/><strong>Browse the catalogue</strong><small>Products, categories and specifications</small></Link>
      {pages?.show_careers !== false && <Link href={`/shop/${slug}/careers`} className="sip-tile"><Briefcase aria-hidden="true"/><strong>Work with us</strong><small>Current openings</small></Link>}
      {auctionsLink && <Link href="/supplierlogin" className="sip-tile"><Gavel aria-hidden="true"/><strong>Supply to us</strong><small>Supplier portal: RFQs, orders, invoices and payments</small></Link>}
      <Link href={`/shop/${slug}/customer-care`} className="sip-tile"><Headset aria-hidden="true"/><strong>Contact us</strong><small>Phone, email and WhatsApp</small></Link>
    </section>
  </div>;
}

export function CareersPage({storeName, conf}: Common) {
  const pages = conf?.pages;
  const email = pages?.careers_email || conf?.contact.email || "";
  const openings = (pages?.openings || []).filter(o => o.is_open);
  const [openIndex, setOpenIndex] = useState<number | null>(openings.length === 1 ? 0 : null);
  const departments = [...new Set(openings.map(o => o.department).filter(Boolean))];
  const [dept, setDept] = useState("");
  const shown = openings.filter(o => !dept || o.department === dept);
  const apply = (o?: StoreOpening) => `mailto:${email}?subject=${encodeURIComponent(o ? `Application: ${o.title}${o.location ? ` (${o.location})` : ""}` : `Speculative application – ${storeName}`)}`;
  return <div className="sip">
    <Hero kicker="Careers" title={`Work at ${storeName}`} text={pages?.careers_intro || "We are a growing team in sales, warehousing, logistics and customer service. If you like solving problems for busy kitchens and hotels, we would like to hear from you."} icon={Briefcase}/>
    <section className="sip-card">
      <header className="sip-card-head"><h2>Current openings <span className="sip-count">{openings.length}</span></h2>
        {departments.length > 1 && <div className="sip-chips" role="group" aria-label="Filter by department"><button type="button" aria-pressed={!dept} onClick={() => setDept("")}>All</button>{departments.map(d => <button key={d} type="button" aria-pressed={dept === d} onClick={() => setDept(d)}>{d}</button>)}</div>}</header>
      {shown.length ? <ul className="sip-jobs">{shown.map((o, i) => { const open = openIndex === i; return <li key={`${o.title}-${i}`} className={open ? "is-open" : ""}>
        <button type="button" className="sip-job-head" aria-expanded={open} onClick={() => setOpenIndex(open ? null : i)}>
          <span><strong>{o.title}</strong><small>{[o.department, o.location, EMPLOYMENT[o.employment_type], o.experience].filter(Boolean).join(" · ")}</small></span>
          {o.posted_on && <em>Posted {formatDate(o.posted_on)}</em>}<ChevronDown aria-hidden="true"/></button>
        {open && <div className="sip-job-body">{paragraphs(o.description).map((p, j) => <p key={j}>{p}</p>)}{!o.description && <p>Details are shared during the first conversation.</p>}
          {email ? <a className="button-primary" href={apply(o)}><Mail aria-hidden="true"/>Apply by email</a> : <p className="sip-muted">Applications open soon.</p>}</div>}
      </li>; })}</ul>
        : <div className="sip-empty"><Users aria-hidden="true"/><strong>No open positions right now</strong><p>New roles are posted here first. You are welcome to send your CV for future openings.</p></div>}
    </section>
    {email && <section className="sip-card sip-cta"><div><h2>Don&apos;t see the right role?</h2><p>Send your CV and the kind of work you are looking for. We keep applications on file for six months.</p></div><a className="button-secondary" href={apply()}><Mail aria-hidden="true"/>Send your CV</a></section>}
  </div>;
}

export function CustomerCarePage({slug, conf, signedIn, onLogin, onPolicy}: Common & {signedIn: boolean; onLogin: () => void; onPolicy: (k: "terms" | "returns" | "privacy") => void}) {
  const c = conf?.contact; const wa = (c?.whatsapp || "").replace(/[^0-9]/g, "");
  const faqs = conf?.pages.faqs.length ? conf.pages.faqs : [
    {question: "How do I see my prices?", answer: "Sign in with your business login. Your agreed prices, discounts and taxes appear in the cart before you place the order."},
    {question: "Where is my order?", answer: "Use Track your order with your order number or purchase order reference. You can also open My orders after signing in."},
    {question: "Can I cancel or change an order?", answer: "Orders that are not yet dispatched can be cancelled from My orders. For changes, contact customer care with the order number."},
    {question: "How do I report a damaged or wrong delivery?", answer: "Register a complaint under Complaints & returns within 48 hours of delivery, with photos if possible. You will receive a private tracking link."},
  ];
  const [open, setOpen] = useState<number | null>(0);
  const policies = (["returns", "terms", "privacy"] as const).filter(k => conf?.policies[k]?.trim());
  return <div className="sip">
    <Hero kicker="Customer care" title="How can we help?" text={conf?.pages.care_intro || "Questions about an order, a delivery, an invoice or a return — our team is here to help."} icon={Headset}/>
    <section className="sip-actions" aria-label="Help topics">
      <Link href={`/shop/${slug}/track-order`} className="sip-tile"><Truck aria-hidden="true"/><strong>Track your order</strong><small>Status and delivery progress</small></Link>
      <Link href={`/shop/${slug}/support`} className="sip-tile"><RotateCcw aria-hidden="true"/><strong>Complaints & returns</strong><small>{signedIn ? "Register or follow up a complaint" : "Sign in to register a complaint"}</small></Link>
      {policies.includes("returns") && <button type="button" className="sip-tile" onClick={() => onPolicy("returns")}><FileText aria-hidden="true"/><strong>Returns policy</strong><small>What can be returned and how</small></button>}
      {!signedIn && <button type="button" className="sip-tile" onClick={onLogin}><LockKeyhole aria-hidden="true"/><strong>Business login</strong><small>Orders, statements and invoices</small></button>}
    </section>
    <div className="sip-split">
      <section className="sip-card" id="faq"><h2>Frequently asked questions</h2><div className="sip-faq">{faqs.map((f, i) => <div key={i} className={open === i ? "is-open" : ""}>
        <button type="button" aria-expanded={open === i} onClick={() => setOpen(open === i ? null : i)}>{f.question}<ChevronDown aria-hidden="true"/></button>
        {open === i && <div>{paragraphs(f.answer).map((p, j) => <p key={j}>{p}</p>)}</div>}</div>)}</div></section>
      <aside className="sip-card"><h2>Contact us</h2>
        {c && (c.phone || c.email || wa || c.address || c.hours) ? <ul className="sip-contact">
          {c.phone && <li><Phone aria-hidden="true"/><span><small>Call</small><a href={`tel:${c.phone.replace(/\s/g, "")}`}>{c.phone}</a></span></li>}
          {wa && <li><MessageCircle aria-hidden="true"/><span><small>WhatsApp</small><a href={`https://wa.me/${wa}`} target="_blank" rel="noopener noreferrer">{c.whatsapp}</a></span></li>}
          {c.email && <li><Mail aria-hidden="true"/><span><small>Email</small><a href={`mailto:${c.email}`}>{c.email}</a></span></li>}
          {c.hours && <li><Clock aria-hidden="true"/><span><small>Hours</small>{c.hours}</span></li>}
          {c.address && <li><MapPin aria-hidden="true"/><span><small>Address</small>{c.address}</span></li>}
        </ul> : <p className="sip-muted">Contact your account manager, or sign in and register a request under Complaints & returns.</p>}
        {policies.length > 0 && <div className="sip-policies">{policies.map(k => <button key={k} type="button" onClick={() => onPolicy(k)}>{k === "terms" ? "Terms of sale" : k === "returns" ? "Returns & refunds" : "Privacy notice"}</button>)}</div>}
      </aside>
    </div>
  </div>;
}

const STEPS: [string, string[]][] = [["Placed", ["draft"]], ["Confirmed", ["confirmed", "credit_approved"]], ["Being prepared", ["allocated", "picking", "packed"]], ["Dispatched", ["dispatched"]], ["Delivered", ["delivered", "closed"]]];
function stepOf(o: PortalOrder) { const i = STEPS.findIndex(([, s]) => s.includes(o.status)); return i < 0 ? 0 : i; }

export function TrackOrderPage({slug, canShop, signedIn, onLogin, onOpen}: Common & {canShop: boolean; signedIn: boolean; onLogin: () => void; onOpen: (o: PortalOrder) => void}) {
  const [q, setQ] = useState(""); const [busy, setBusy] = useState(false); const [error, setError] = useState<unknown>(null);
  const [results, setResults] = useState<PortalOrder[] | null>(null);
  async function search(e: React.FormEvent) {
    e.preventDefault(); if (!canShop) { onLogin(); return; }
    setBusy(true); setError(null);
    try { setResults((await api.portalOrders(1, q.trim())).items.slice(0, 10)); } catch (x) { setError(x); } finally { setBusy(false); }
  }
  return <div className="sip">
    <Hero kicker="Order status" title="Track your order" text="Enter your order number (for example SO-00012) or your purchase order reference." icon={Truck}/>
    <section className="sip-card sip-track">
      <form className="sip-track-form" role="search" onSubmit={search}><Search aria-hidden="true"/>
        <input aria-label="Order number or PO reference" placeholder="Order number or PO reference" maxLength={80} value={q} onChange={e => setQ(e.target.value)} disabled={!canShop}/>
        <button className="button-primary" disabled={busy}>{canShop ? (busy ? "Searching…" : "Track") : "Sign in to track"}</button></form>
      {!canShop && <p className="sip-muted">{signedIn ? "This login is not linked to an active customer account for this store." : "Orders are private to your business. Sign in with your business login to see their status."}</p>}
      <ErrorMessage error={error}/>
      {results && (results.length ? <ul className="sip-orders">{results.map(o => { const at = stepOf(o); const cancelled = o.status === "cancelled"; return <li key={o.id}>
        <header><span><strong>{o.code}</strong><small>{[o.customer_reference && `PO ${o.customer_reference}`, `Placed ${formatDate(o.created_at)}`].filter(Boolean).join(" · ")}</small></span><b>{formatMoney(o.total_amount, o.currency)}</b></header>
        {cancelled ? <p className="sip-cancelled">This order was cancelled.</p> : <ol className="sip-steps">{STEPS.map(([label], i) => <li key={label} className={i < at ? "done" : i === at ? "current" : ""}><span aria-hidden="true">{i <= at ? <Check/> : i + 1}</span>{label}</li>)}</ol>}
        <footer><span>{o.delivery.method === "pickup" ? "Collection" : "Delivery"}{o.delivery.requested_date ? ` requested for ${formatDate(o.delivery.requested_date)}` : ""} · {o.delivery_status.replaceAll("_", " ")}</span><button type="button" className="button-secondary" onClick={() => onOpen(o)}><PackageCheck aria-hidden="true"/>Order details</button></footer>
      </li>; })}</ul> : <p className="sip-empty-line">No order matches “{q}”. Check the number, or <Link href={`/shop/${slug}/customer-care`}>contact customer care</Link>.</p>)}
    </section>
  </div>;
}

/** Complaints & returns inside the storefront: the customer-service portal for signed-in customers, a sign-in prompt otherwise. */
export function SupportPage({canShop, signedIn, onLogin}: {canShop: boolean; signedIn: boolean; onLogin: () => void}) {
  return <div className="sip">
    <Hero kicker="Customer care" title="Complaints & returns" text="Report a damaged, missing or wrong delivery, request a return, and follow every case to resolution." icon={RotateCcw}/>
    {canShop ? <section className="sip-card sip-support"><SessionProvider><ServiceWorkspace portal embedded/></SessionProvider></section>
      : <section className="sip-card sip-cta"><div><h2>Sign in to register or follow a complaint</h2><p>{signedIn ? "This login is not linked to an active customer account for this store." : "Complaints are linked to your business orders, so we need to know who you are. You can also open the private tracking link from your complaint email."}</p></div>
        {!signedIn && <button type="button" className="button-primary" onClick={onLogin}><LockKeyhole aria-hidden="true"/>Business login</button>}</section>}
  </div>;
}
