"use client";
/* Storefront chrome: header actions (account menu, orders, wishlist, cart) and the footer help band,
   payment methods, app links and social links. */
import {useEffect, useRef, useState} from "react";
import Link from "next/link";
import {Banknote, ChevronDown, CircleHelp, Facebook, FileText, Gavel, Heart, Instagram, Landmark, Linkedin, LogOut, Mail, MapPin, Package, Palette, RotateCcw, ShoppingCart, Smartphone, Truck, Twitter, UserRound, Wallet, Youtube} from "lucide-react";
import type {PaymentMethod, StoreConfig} from "@nexahoreca/api-client";
import "./store-chrome.css";

type MenuProps = {
  slug: string; name: string; business?: string; canShop: boolean; busy: boolean; features: (k: keyof StoreConfig["features"]) => boolean;
  onNavigate: (section: string) => void; onSignOut: () => void;
};

const initials = (name: string) => name.split(/\s+/).filter(Boolean).map(w => w[0]).slice(0, 2).join("").toUpperCase() || "?";

export function AccountMenu({slug, name, business, canShop, busy, features, onNavigate, onSignOut}: MenuProps) {
  const [open, setOpen] = useState(false); const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);
  const go = (section: string) => { setOpen(false); onNavigate(section); };
  const first = name.split(/\s+/)[0];
  return <div className="stc-menu" ref={ref}>
    <button type="button" className="stc-hi" aria-haspopup="menu" aria-expanded={open} aria-label={`Hi, ${first}: account menu`} onClick={() => setOpen(!open)}><UserRound aria-hidden="true"/><span>Hi, {first}</span><ChevronDown aria-hidden="true"/></button>
    {open && <div className="stc-pop" role="menu" aria-label="Your account">
      <div className="stc-who"><span className="stc-avatar" aria-hidden="true">{initials(name)}</span><span><strong>{name}</strong>{business && <small>{business}</small>}{canShop && <button type="button" role="menuitem" className="stc-profile" onClick={() => go("account")}>Your account ›</button>}</span></div>
      {canShop && <ul>
        <li><button type="button" role="menuitem" onClick={() => go("orders")}><Package aria-hidden="true"/>Orders</button></li>
        <li><Link role="menuitem" href={`/shop/${slug}/track-order`} onClick={() => setOpen(false)}><Truck aria-hidden="true"/>Track an order</Link></li>
        {features("support_link") && <li><Link role="menuitem" href={`/shop/${slug}/support`} onClick={() => setOpen(false)}><RotateCcw aria-hidden="true"/>Returns &amp; complaints</Link></li>}
        <li><button type="button" role="menuitem" onClick={() => go("account")}><MapPin aria-hidden="true"/>Addresses</button></li>
        <li><button type="button" role="menuitem" onClick={() => go("account")}><Wallet aria-hidden="true"/>Statements &amp; balances</button></li>
        {features("wishlist") && <li><button type="button" role="menuitem" onClick={() => go("wishlist")}><Heart aria-hidden="true"/>Wishlist</button></li>}
        {features("packaging_enquiries") && <li><button type="button" role="menuitem" onClick={() => go("enquiries")}><Palette aria-hidden="true"/>Custom packaging</button></li>}
        {features("customer_auctions") && <li><button type="button" role="menuitem" onClick={() => go("auctions")}><Gavel aria-hidden="true"/>My auctions</button></li>}
      </ul>}
      <ul><li><Link role="menuitem" href={`/shop/${slug}/customer-care`} onClick={() => setOpen(false)}><CircleHelp aria-hidden="true"/>Need help?</Link></li></ul>
      <button type="button" role="menuitem" className="stc-signout" disabled={busy} onClick={() => { setOpen(false); onSignOut(); }}><LogOut aria-hidden="true"/>Sign out</button>
    </div>}
  </div>;
}

export function HeaderIcons({canShop, cartCount, wishCount, features, onNavigate, onLogin}: {canShop: boolean; cartCount: number; wishCount: number; features: (k: keyof StoreConfig["features"]) => boolean; onNavigate: (s: string) => void; onLogin: () => void}) {
  const open = (s: string) => canShop ? onNavigate(s) : onLogin();
  return <div className="stc-icons">
    <button type="button" className="stc-icon" onClick={() => open("orders")} aria-label="Orders"><Package aria-hidden="true"/><span>Orders</span></button>
    {features("wishlist") && <button type="button" className="stc-icon" onClick={() => open("wishlist")} aria-label={canShop ? `Wishlist (${wishCount})` : "Wishlist"}><Heart aria-hidden="true"/><span>Wishlist</span>{wishCount > 0 && <b className="stc-count is-wish" aria-hidden="true">{wishCount}</b>}</button>}
    <button type="button" className="stc-icon stc-cart" onClick={() => onNavigate("cart")} aria-label={canShop ? `Cart (${cartCount})` : "Cart"}><ShoppingCart aria-hidden="true"/><span>Cart</span>{cartCount > 0 && <b className="stc-count" aria-hidden="true">{cartCount}</b>}</button>
  </div>;
}

export function HelpBand({slug, conf}: {slug: string; conf: StoreConfig}) {
  const c = conf.contact;
  if (!conf.footer.help_band) return null;
  return <section className="stc-help" aria-label="Customer support"><div className="shop-container">
    <div><h2>{conf.footer.help_heading || "We're always here to help"}</h2><p>Reach out to us through any of these support channels</p></div>
    <ul>
      <li><Link href={`/shop/${slug}/customer-care`}><CircleHelp aria-hidden="true"/><span><small>Help centre</small><strong>Customer care</strong></span></Link></li>
      {c.email && <li><a href={`mailto:${c.email}`}><Mail aria-hidden="true"/><span><small>Email support</small><strong>{c.email}</strong></span></a></li>}
      {c.phone && <li><a href={`tel:${c.phone.replace(/\s/g, "")}`}><Smartphone aria-hidden="true"/><span><small>Call us</small><strong>{c.phone}</strong></span></a></li>}
    </ul>
  </div></section>;
}

const PAY: Record<PaymentMethod, [string, string]> = {
  upi: ["UPI", "pay-upi"], visa: ["VISA", "pay-visa"], mastercard: ["Mastercard", "pay-mc"], rupay: ["RuPay", "pay-rupay"], amex: ["AMEX", "pay-amex"],
  netbanking: ["Net banking", "pay-plain"], neft_rtgs: ["NEFT / RTGS", "pay-plain"], cheque: ["Cheque", "pay-plain"], cash: ["CASH", "pay-cash"], credit_account: ["Credit account", "pay-credit"],
};
export function PaymentBadges({methods}: {methods: PaymentMethod[]}) {
  if (!methods.length) return null;
  return <ul className="stc-pay" aria-label="Accepted payment methods">{methods.map(m => <li key={m} className={PAY[m][1]}>{m === "credit_account" ? <FileText aria-hidden="true"/> : m === "neft_rtgs" || m === "netbanking" ? <Landmark aria-hidden="true"/> : m === "cash" ? <Banknote aria-hidden="true"/> : null}{PAY[m][0]}</li>)}</ul>;
}

export function AppsAndSocial({conf}: {conf: StoreConfig}) {
  const f = conf.footer;
  const social = ([["facebook", Facebook, "Facebook"], ["x", Twitter, "X"], ["instagram", Instagram, "Instagram"], ["linkedin", Linkedin, "LinkedIn"], ["youtube", Youtube, "YouTube"]] as const).filter(([k]) => f[k]);
  if (!f.app_ios_url && !f.app_android_url && !social.length) return null;
  return <div className="stc-connect"><div className="shop-container">
    {(f.app_ios_url || f.app_android_url) && <div><h3>Order on the go</h3><div className="stc-apps">
      {f.app_ios_url && <a href={f.app_ios_url} target="_blank" rel="noopener noreferrer"><Smartphone aria-hidden="true"/><span><small>Download on the</small>App Store</span></a>}
      {f.app_android_url && <a href={f.app_android_url} target="_blank" rel="noopener noreferrer"><Smartphone aria-hidden="true"/><span><small>Get it on</small>Google Play</span></a>}</div></div>}
    {social.length > 0 && <div><h3>Connect with us</h3><ul className="stc-social">{social.map(([k, Icon, label]) => <li key={k}><a href={f[k]} target="_blank" rel="noopener noreferrer" aria-label={label}><Icon aria-hidden="true"/></a></li>)}</ul></div>}
  </div></div>;
}
