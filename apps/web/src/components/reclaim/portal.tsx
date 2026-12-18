"use client";
/* RECLAIM for people and businesses: its own sign-in, a phone-first frame (bottom tabs on phones, top tabs on wider screens) and the home page.
   These accounts cannot open any NexaHORECA page or data. */
import {createContext, useCallback, useContext, useEffect, useRef, useState, type FormEvent, type ReactNode} from "react";
import Link from "next/link";
import {usePathname, useRouter} from "next/navigation";
import {BadgeCheck, Bell, Briefcase, Navigation, Video, Camera, CheckCircle2, ChevronRight, CircleUserRound, Clock, CreditCard, FileCheck2, Home, Inbox, LogOut, MapPin, Menu, PenLine, Plus, Scale, Sparkles, Star, Wrench, X, XCircle} from "lucide-react";
import {GROUP, IconTile, ThemePicker, serviceIcon, tone, useTheme} from "./look";
import {CardRow, usePlaces} from "./pickers";
import {ApiError} from "@nexahoreca/api-client";
import {api} from "@/lib/api";
import "./reclaim.css";

export type Service = {id: string; code?: string; name: string; description: string; rules: string[]; category: string; model: "commission" | "subscription"};
export type Me = {full_name: string; email: string; is_open: boolean;
  account: {code: string; name: string; holder: "individual" | "business"; status: "active" | "suspended"; provider_status: "none" | "pending" | "returned" | "approved" | "rejected";
    role: "owner" | "member"; status_text: string; review_note: string};
  has_photo: boolean; country: string; can_request: boolean; can_offer: boolean; can_apply: boolean; categories: Record<string, string>;
  services: Service[]; served: Record<string, string[]>; care: {place_types: Record<string, string>; needs: Record<string, string>; attendants: Record<string, string>}};
// eslint-disable-next-line @next/next/no-img-element -- a small fixed SVG; no resizing needed
export const Brand = () => <span className="rcl-brand"><img src="/sevasutra/icon.svg" alt="" width={40} height={40}/>SevaSutra</span>;
const signOut = () => fetch("/api/auth/logout", {method: "POST"});
/** Where an account belongs after signing in here, or null when it has nothing to do with RECLAIM. */
const home = (permissions: string[]) => permissions.includes("reclaim.portal") ? "/reclaim-portal" : permissions.includes("reclaim.view") ? "/reclaim" : permissions.includes("reclaim.arbitrate") ? "/reclaim/arbitration" : null;
export const rupees = (x: string | number | null | undefined) => x === null || x === undefined || x === "" ? "—" : `₹${Number(x).toLocaleString("en-IN", {maximumFractionDigits: 2})}`;
export const day = (x?: string | null) => x ? new Date(x.length === 10 ? `${x}T00:00:00` : x).toLocaleDateString("en-IN", {day: "numeric", month: "short", year: "numeric"}) : "";

/** Signs in through the web server, which keeps the session in secure cookies. Returns the account's permissions. */
export async function signIn(email: string, password: string): Promise<string[]> {
  const response = await fetch("/api/auth/login", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({email: email.trim(), password, client_name: "RECLAIM"})});
  const result = await response.json(); if (!response.ok) throw new Error(result.error?.message || "Sign in could not be completed.");
  return result.user?.permissions || [];
}

/** An API problem in plain words, with each field it concerns. */
export function Problem({error}: {error: unknown}) {
  if (!error) return null;
  const fields = error instanceof ApiError ? error.fields || [] : [];
  return <div role="alert" className="error-box"><strong>{error instanceof Error ? error.message : "Something went wrong. Please try again."}</strong>
    {fields.map(f => { const name = f.field.replace(/^body\.?/, "").replaceAll("_", " "); const text = f.message.replace(/^Value error, /, "");
      return <p key={f.field}>{name ? `${name}: ${text}` : text}</p>; })}</div>;
}

type Verified = {registered: boolean; phone?: string; phone_token?: string; user?: {permissions: string[]}};
export const PHONE_TOKEN = "rcl-phone-token";

/** Sign in with the mobile number and a code sent by SMS, as in other apps. A number without an account goes on to registration.
    Email and password stay available for accounts made that way (and for RECLAIM staff). */
export function ReclaimLogin() {
  const router = useRouter(); const [mode, setMode] = useState<"phone" | "code" | "email">("phone");
  const [phone, setPhone] = useState(""); const [code, setCode] = useState(""); const [testCode, setTestCode] = useState(""); const [sentTo, setSentTo] = useState(""); const [wait, setWait] = useState(0);
  const [email, setEmail] = useState(""); const [password, setPassword] = useState(""); const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false);
  useEffect(() => { let live = true; void api.me().then(u => { const to = home(u.permissions); if (live && to) router.replace(to); }).catch(() => undefined); return () => { live = false; }; }, [router]);
  useEffect(() => { if (wait <= 0) return; const t = setTimeout(() => setWait(wait - 1), 1000); return () => clearTimeout(t); }, [wait]);
  async function run(task: () => Promise<void>) { setBusy(true); setError(null); try { await task(); } catch (x) { setError(x); } finally { setBusy(false); } }
  const send = () => run(async () => {
    const r = await api.request<{phone: string; test_code?: string}>("/reclaim/public/phone/start", "POST", {phone: phone.trim()});
    setSentTo(r.phone); setTestCode(r.test_code || ""); setCode(""); setMode("code"); setWait(30);
  });
  const verify = (e: FormEvent) => { e.preventDefault(); void run(async () => {
    const r = await api.request<Verified>("/reclaim/public/phone/verify", "POST", {phone: sentTo, code: code.trim()});
    if (r.registered) { const to = home(r.user?.permissions || []); if (!to) { await signOut(); throw new Error("This number is not registered for SevaSutra."); } router.replace(to); return; }
    sessionStorage.setItem(PHONE_TOKEN, r.phone_token || ""); router.push("/reclaim-register");
  }); };
  const byEmail = (e: FormEvent) => { e.preventDefault(); void run(async () => {
    const to = home(await signIn(email, password)); setPassword("");
    if (!to) { await signOut(); throw new Error("This account is not registered for SevaSutra."); }
    router.replace(to);
  }); };
  return <main className="rcl-theme rcl-login"><section><Brand/><h1>Trusted help, wherever you are.</h1><p>Temple poojas and rites done on your behalf, care for your family, and help for your business: by checked providers in your city.</p></section>
    {mode === "phone" && <form method="post" onSubmit={e => { e.preventDefault(); void send(); }}><h2>Sign in or create an account</h2>
      <label>Mobile number<input type="tel" inputMode="tel" autoComplete="tel" required minLength={6} maxLength={24} placeholder="98200 12345" value={phone} onChange={e => setPhone(e.target.value)}/>
        <small className="muted">An Indian number, or start with your country code (+971…, +1…). We send you a 6-digit code.</small></label>
      <Problem error={error}/><button className="button-primary" disabled={busy}>{busy ? "Sending…" : "Send code"}</button>
      <p className="rcl-switch"><button type="button" className="rcl-link" onClick={() => { setError(null); setMode("email"); }}>Sign in with email instead</button></p></form>}
    {mode === "code" && <form method="post" onSubmit={verify}><h2>Enter the code</h2><p className="muted">Sent by SMS to <strong>{sentTo}</strong>.</p>
      {testCode && <p className="rcl-note" role="status">Testing: SMS is simulated, so your code is <strong className="rcl-mono">{testCode}</strong>.</p>}
      <label>6-digit code<input inputMode="numeric" autoComplete="one-time-code" required pattern="[0-9]{6}" maxLength={6} className="rcl-code" value={code} onChange={e => setCode(e.target.value.replace(/\D/g, ""))} autoFocus/></label>
      <Problem error={error}/><button className="button-primary" disabled={busy || code.length !== 6}>{busy ? "Checking…" : "Continue"}</button>
      <p className="rcl-switch">{wait > 0 ? <span className="muted">You can ask for a new code in {wait} s.</span> : <button type="button" className="rcl-link" onClick={() => void send()}>Send a new code</button>}
        {" · "}<button type="button" className="rcl-link" onClick={() => { setError(null); setMode("phone"); }}>Change number</button></p></form>}
    {mode === "email" && <form method="post" onSubmit={byEmail}><h2>Sign in with email</h2><label>Email<input type="email" autoComplete="username" required maxLength={254} value={email} onChange={e => setEmail(e.target.value)}/></label>
      <label>Password<input type="password" autoComplete="current-password" required maxLength={256} value={password} onChange={e => setPassword(e.target.value)}/></label>
      <p className="rcl-forgot"><Link href="/reset-password?for=reclaim">Forgot your password?</Link></p>
      <Problem error={error}/><button className="button-primary" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
      <p className="rcl-switch"><button type="button" className="rcl-link" onClick={() => { setError(null); setMode("phone"); }}>Use my mobile number</button></p></form>}</main>;
}

/** A public RECLAIM page (registration, invitations): the brand bar and a centred column. */
export function PublicFrame({children}: {children: ReactNode}) {
  return <div className="rcl-theme rcl-portal"><header><Link href="/reclaim-login" aria-label="SevaSutra sign in"><Brand/></Link><Link className="rcl-header-link" href="/reclaim-login">Sign in</Link></header><main className="rcl-narrow">{children}</main></div>;
}

const MeContext = createContext<{me: Me; reload: () => Promise<void>} | null>(null);
export const usePortal = () => useContext(MeContext)!;

/** The signed-in portal: loads who this is, sends strangers to sign-in, and shows the pages this person may use:
    top tabs on wide screens, a menu behind the ☰ button on phones. */
export function PortalFrame({children}: {children: ReactNode}) {
  const router = useRouter(); const path = usePathname(); const [me, setMe] = useState<Me | null>(null); const [error, setError] = useState(""); const [open, setOpen] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null); const firstLink = useRef<HTMLAnchorElement>(null);
  const load = useCallback(() => api.request<Me>("/reclaim/portal/me").then(setMe).catch((e: unknown) => {
    if (e instanceof ApiError && (e.status === 401 || e.status === 403)) router.replace("/reclaim-login"); else setError("SevaSutra could not be loaded. Check your connection and try again.");
  }), [router]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (!open) return;
    firstLink.current?.focus(); document.body.style.overflow = "hidden";
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") { setOpen(false); menuButton.current?.focus(); } };
    window.addEventListener("keydown", key); return () => { window.removeEventListener("keydown", key); document.body.style.overflow = ""; };
  }, [open]);
  const theme = useTheme();
  type Tab = [string, string, typeof Home, string, string];
  const tabs: Tab[] = me ? [["/reclaim-portal", "Home", Home, "indigo", "Home"], ["/reclaim-portal/requests", "My requests", Briefcase, "saffron", "Requests"],
    ...(me.can_offer ? [["/reclaim-portal/work", "Work", Wrench, "teal", "Work"] as Tab]
      : me.can_apply || me.account.provider_status === "pending" ? [["/reclaim-portal/offer", "Offer services", BadgeCheck, "teal", "Offer"] as Tab] : []),
    ["/reclaim-portal/account", "Account", CircleUserRound, "violet", "Account"]] : [];
  const current = (href: string) => href === "/reclaim-portal" ? path === href : path.startsWith(href);
  const out = () => void signOut().then(() => router.replace("/reclaim-login"));
  const first = me?.full_name.split(" ")[0] || "";
  return <div className="rcl-theme rcl-portal rcl-app" data-theme={theme}><header>
      {me && <button ref={menuButton} type="button" className="rcl-menu-button" aria-label="Open the menu" aria-expanded={open} aria-controls="rcl-menu" onClick={() => setOpen(true)}><Menu aria-hidden="true"/></button>}
      <Link href="/reclaim-portal" aria-label="SevaSutra home" className="rcl-home-link"><Brand/></Link>
      {me && <p className="rcl-welcome">Welcome, <strong>{first}</strong></p>}
      {me && <div className="rcl-who"><span>{me.full_name}<small>{me.account.name !== me.full_name ? me.account.name : me.account.code}</small></span>
        <button type="button" onClick={out}><LogOut aria-hidden="true"/><span>Sign out</span></button></div>}</header>
    {tabs.length > 0 && <nav className="rcl-tabbar" aria-label="SevaSutra">{tabs.map(([href, label, Icon, , short]) => <Link key={href} href={href} aria-current={current(href) ? "page" : undefined}><Icon aria-hidden="true"/><span className="rcl-tab-long">{label}</span><span className="rcl-tab-short" aria-hidden="true">{short}</span></Link>)}</nav>}
    {open && me && <div className="rcl-drawer-backdrop" onClick={() => setOpen(false)}>
      <nav id="rcl-menu" className="rcl-drawer" role="dialog" aria-modal="true" aria-label="Menu" onClick={e => e.stopPropagation()}>
        <div className="rcl-drawer-head"><Brand/><button type="button" aria-label="Close the menu" onClick={() => { setOpen(false); menuButton.current?.focus(); }}><X aria-hidden="true"/></button></div>
        <div className="rcl-drawer-me"><span className="rcl-avatar" aria-hidden="true">{first.slice(0, 1)}</span><span><strong>{me.full_name}</strong><small>{me.account.code}{me.account.name !== me.full_name ? ` · ${me.account.name}` : ""}</small></span></div>
        <ul>{tabs.map(([href, label, Icon, t], n) => <li key={href}><Link ref={n === 0 ? firstLink : undefined} href={href} aria-current={current(href) ? "page" : undefined} onClick={() => setOpen(false)}>
          <IconTile icon={Icon} tone={t} size="sm"/>{label}<ChevronRight aria-hidden="true"/></Link></li>)}</ul>
        <div className="rcl-drawer-theme"><ThemePicker/></div>
        <button type="button" className="rcl-drawer-out" onClick={out}><IconTile icon={LogOut} tone="slate" size="sm"/>Sign out</button>
      </nav></div>}
    <main>{me ? <MeContext.Provider value={{me, reload: load}}>{children}</MeContext.Provider>
      : error ? <section className="rcl-card"><p role="alert">{error}</p><div><button type="button" className="button-primary" onClick={() => { setError(""); void load(); }}>Try again</button></div></section> : <p>Opening SevaSutra…</p>}</main></div>;
}

export function StatusBanner({me}: {me: Me}) {
  const {status, provider_status, status_text, review_note, role} = me.account;
  if (status === "suspended") return <div className="rcl-status is-suspended" role="status"><Clock aria-hidden="true"/><div><strong>{status_text}</strong>{review_note && <p>SevaSutra says: “{review_note}”</p>}</div></div>;
  if (provider_status === "pending" || provider_status === "returned" || provider_status === "rejected")
    return <div className={`rcl-status is-${provider_status}`} role="status"><Clock aria-hidden="true"/><div><strong>{status_text}</strong>{review_note && <p>SevaSutra says: “{review_note}”</p>}
      {provider_status !== "pending" && role === "owner" && <Link className="button-primary" href="/reclaim-portal/offer">Update my application</Link>}</div></div>;
  return null;
}

export function ReclaimPortal() { return <PortalFrame><PortalHome/></PortalFrame>; }

type Update = {key: string; kind: string; action: boolean; title: string; text: string; href: string; at: string | null; case_code: string; new: boolean};
const ICONS: Record<string, [typeof Home, string]> = {new_request: [Sparkles, "saffron"], more_requests: [Wrench, "saffron"], responses: [Inbox, "indigo"], returned: [PenLine, "rose"],
  pay: [CreditCard, "rose"], proof: [FileCheck2, "teal"], dispute: [Scale, "rose"], completed: [CheckCircle2, "green"], chosen: [BadgeCheck, "green"], awaiting: [Clock, "slate"],
  released: [CheckCircle2, "green"], not_chosen: [XCircle, "slate"], meeting: [Video, "violet"], started: [Navigation, "teal"],
  rate: [Star, "saffron"], reviewed: [Star, "indigo"]};
const ago = (x: string | null) => { if (!x) return ""; const m = Math.round((Date.now() - new Date(x).getTime()) / 60000);
  return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : day(x); };

/** Everything waiting for this person, then recent news, newest first. Opening Home marks them seen; opening one hides it from Home. */
// keepalive: the request still goes through while the app moves to the next page
const opened = (key: string) => { void fetch("/api/reclaim/portal/updates/opened", {method: "POST", credentials: "same-origin", keepalive: true,
  headers: {"Content-Type": "application/json"}, body: JSON.stringify({key})}).catch(() => undefined); };

function Updates() {
  const [data, setData] = useState<{items: Update[]; new: number; to_do: number} | null>(null);
  useEffect(() => { void api.request<{items: Update[]; new: number; to_do: number}>("/reclaim/portal/updates").then(x => {
    setData(x); if (x.new) void api.request("/reclaim/portal/updates/seen", "POST", {}).catch(() => undefined); }).catch(() => undefined); }, []);
  if (!data) return null;
  if (!data.items.length) return <p className="rcl-note"><Bell aria-hidden="true"/>No new updates. We will show new requests, responses and completed work here.</p>;
  return <section className="rcl-updates" aria-labelledby="updates-title"><h2 id="updates-title"><Bell aria-hidden="true"/>Updates{data.new > 0 && <span className="rcl-count">{data.new} new</span>}</h2>
    <ul>{data.items.map((u, i) => { const [Icon, t] = ICONS[u.kind] || [Bell, "slate"];
      return <li key={u.key || `${u.kind}-${u.href}-${i}`}><Link href={u.href} onClick={() => opened(u.key)} className={`rcl-update${u.action ? " is-action" : ""}`}><IconTile icon={Icon} tone={t}/>
        <span><strong>{u.title}{u.new && <em className="rcl-new">New</em>}</strong><span>{u.text}</span><small>{u.case_code}{u.at && ` · ${ago(u.at)}`}{u.action && " · Needs you"}</small></span>
        <ChevronRight aria-hidden="true"/></Link></li>; })}</ul></section>;
}

function PortalHome() {
  const {me} = usePortal(); const theme = useTheme();
  const groups = Object.entries(me.categories).map(([key, label]) => [key, label, me.services.filter(s => s.category === key)] as const).filter(([, , list]) => list.length);
  const canAsk = me.can_request && me.is_open;
  return <><h1 className="rcl-hello">Namaste, {me.full_name.split(" ")[0]}<span>What can SevaSutra do for you today?</span></h1>
    {!me.is_open && <p className="rcl-note">SevaSutra is not taking new requests at the moment.</p>}<StatusBanner me={me}/>
    {!me.has_photo && me.account.role === "owner" && <Link className="rcl-action is-photo" href="/reclaim-portal/photo"><IconTile icon={Camera} tone="violet"/><span><strong>Take your live photo</strong><span>Needed once, before you ask for or offer services.</span></span><ChevronRight aria-hidden="true"/></Link>}
    <Updates/>
    {canAsk && me.has_photo && <Link className="rcl-ask" href="/reclaim-portal/requests/new"><span className="rcl-ask-plus" aria-hidden="true"><Plus/></span>
      <span><strong>Ask for a service</strong><span>Free to post. Checked providers send you a price.</span></span><ChevronRight aria-hidden="true"/></Link>}
    {me.can_apply && me.account.provider_status === "none" && <Link className="rcl-offer" href="/reclaim-portal/offer"><IconTile icon={BadgeCheck} tone="teal"/>
      <span><strong>Offer your services</strong><span>Priests, helpers and businesses: apply once, then respond to requests.</span></span><ChevronRight aria-hidden="true"/></Link>}
    <h2 className="rcl-section-title">What you can ask for</h2>
    {theme === "blue" ? <CategoryList groups={groups} canAsk={canAsk}/> : groups.map(([key, label, list]) => { const g = GROUP[key] || GROUP.other;
      return <CardRow key={key} name={label} className={`rcl-group is-${g.tone}`} title={<h3 id={`group-${key}`}><IconTile icon={g.icon} tone={g.tone} size="sm"/>{label}</h3>}>{list.map(s => { const body = <><IconTile icon={serviceIcon(s.code, s.category)} tone={tone(s.category)}/><strong>{s.name}</strong><span>{s.description}</span></>;
          return canAsk ? <Link key={s.id} className={`rcl-service is-${tone(s.category)}`} href={`/reclaim-portal/requests/new?service=${s.id}`}>{body}</Link>
            : <article key={s.id} className={`rcl-service is-${tone(s.category)}`}>{body}</article>; })}</CardRow>; })}
    <ServedPlaces/></>;
}

/** Simple rows, one per group of services; a row opens to list its services, and a service starts a request (Blue theme). */
function CategoryList({groups, canAsk}: {groups: (readonly [string, string, Service[]])[]; canAsk: boolean}) {
  const [open, setOpen] = useState("");
  return <ul className="rcl-catlist">{groups.map(([key, label, list]) => { const g = GROUP[key] || GROUP.other; const on = open === key;
    return <li key={key} className={on ? "is-open" : undefined}>
      <button type="button" className="rcl-cat" aria-expanded={on} aria-controls={`cat-${key}`} onClick={() => setOpen(on ? "" : key)}>
        <IconTile icon={g.icon} tone={g.tone} size="sm"/><span>{label}</span><small>{list.length}</small><ChevronRight aria-hidden="true" className="rcl-cat-arrow"/></button>
      {on && <ul id={`cat-${key}`} className="rcl-cat-services">{list.map(s => { const body = <><IconTile icon={serviceIcon(s.code, s.category)} tone={tone(s.category)} size="sm"/>
          <span><strong>{s.name}</strong><small>{s.description}</small></span>{canAsk && <ChevronRight aria-hidden="true"/>}</>;
        return <li key={s.id}>{canAsk ? <Link href={`/reclaim-portal/requests/new?service=${s.id}`}>{body}</Link> : <div>{body}</div>}</li>; })}</ul>}</li>; })}</ul>;
}

/** A link to the places where at least one checked provider works (a page of its own: the list can be long). */
function ServedPlaces() {
  const {me} = usePortal(); const all = usePlaces();
  const count = (all || []).filter(p => me.served[p.id]).length;
  if (!count) return null;
  return <Link className="rcl-card rcl-served-link" href="/reclaim-portal/places"><MapPin aria-hidden="true"/><span><strong>See places with providers</strong>
    <small>{count} place{count === 1 ? "" : "s"} where checked providers work</small></span><ChevronRight aria-hidden="true"/></Link>;
}
