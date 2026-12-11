"use client";
/* RECLAIM for people and businesses: its own sign-in, a phone-first frame (bottom tabs on phones, top tabs on wider screens) and the home page.
   These accounts cannot open any NexaHORECA page or data. */
import {createContext, useCallback, useContext, useEffect, useState, type FormEvent, type ReactNode} from "react";
import Link from "next/link";
import {usePathname, useRouter} from "next/navigation";
import {BadgeCheck, Briefcase, CircleUserRound, Clock, Home, LogOut, MapPin, Plus, ShieldCheck, Wrench} from "lucide-react";
import {ApiError} from "@nexahoreca/api-client";
import {api} from "@/lib/api";
import "./reclaim.css";

export type Service = {id: string; name: string; description: string; rules: string[]; category: string; model: "commission" | "subscription"};
export type Me = {full_name: string; email: string; is_open: boolean;
  account: {code: string; name: string; holder: "individual" | "business"; status: "active" | "suspended"; provider_status: "none" | "pending" | "returned" | "approved" | "rejected";
    role: "owner" | "member"; status_text: string; review_note: string};
  can_request: boolean; can_offer: boolean; can_apply: boolean; categories: Record<string, string>;
  services: Service[]; cities: {id: string; name: string; state: string}[]};
export const Brand = () => <span className="rcl-brand"><i aria-hidden="true">R</i>RECLAIM</span>;
const signOut = () => fetch("/api/auth/logout", {method: "POST"});
/** Where an account belongs after signing in here, or null when it has nothing to do with RECLAIM. */
const home = (permissions: string[]) => permissions.includes("reclaim.portal") ? "/reclaim-portal" : permissions.includes("reclaim.view") ? "/reclaim" : null;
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
    {fields.map(f => <p key={f.field}>{f.field.replace(/^body\./, "").replaceAll("_", " ")}: {f.message.replace(/^Value error, /, "")}</p>)}</div>;
}

export function ReclaimLogin() {
  const router = useRouter(); const [email, setEmail] = useState(""); const [password, setPassword] = useState(""); const [error, setError] = useState(""); const [busy, setBusy] = useState(false);
  useEffect(() => { let live = true; void api.me().then(u => { const to = home(u.permissions); if (live && to) router.replace(to); }).catch(() => undefined); return () => { live = false; }; }, [router]);
  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    try {
      const to = home(await signIn(email, password)); setPassword("");
      if (!to) { await signOut(); throw new Error("This account is not registered for RECLAIM."); }
      router.replace(to);
    } catch (x) { setError(x instanceof Error ? x.message : "Cannot connect. Please try again."); } finally { setBusy(false); }
  }
  return <main className="rcl-theme rcl-login"><section><Brand/><h1>Trusted help, wherever you are.</h1><p>Temple poojas and rites done on your behalf, care for your family, and help for your business: by checked providers in your city.</p></section>
    <form method="post" onSubmit={e => void submit(e)}><h2>Sign in to RECLAIM</h2><label>Email<input type="email" autoComplete="username" required maxLength={254} value={email} onChange={e => setEmail(e.target.value)}/></label>
      <label>Password<input type="password" autoComplete="current-password" required maxLength={256} value={password} onChange={e => setPassword(e.target.value)}/></label>
      <p className="rcl-forgot"><Link href="/reset-password?for=reclaim">Forgot your password?</Link></p>
      {error && <p role="alert" className="error-box">{error}</p>}<button className="button-primary" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
      <p className="rcl-switch">New to RECLAIM? <Link href="/reclaim-register">Create an account</Link></p></form></main>;
}

/** A public RECLAIM page (registration, invitations): the brand bar and a centred column. */
export function PublicFrame({children}: {children: ReactNode}) {
  return <div className="rcl-theme rcl-portal"><header><Link href="/reclaim-login" aria-label="RECLAIM sign in"><Brand/></Link><Link className="rcl-header-link" href="/reclaim-login">Sign in</Link></header><main className="rcl-narrow">{children}</main></div>;
}

const MeContext = createContext<{me: Me; reload: () => Promise<void>} | null>(null);
export const usePortal = () => useContext(MeContext)!;

/** The signed-in portal: loads who this is, sends strangers to sign-in, and shows the tabs this person may use. */
export function PortalFrame({children}: {children: ReactNode}) {
  const router = useRouter(); const path = usePathname(); const [me, setMe] = useState<Me | null>(null); const [error, setError] = useState("");
  const load = useCallback(() => api.request<Me>("/reclaim/portal/me").then(setMe).catch((e: unknown) => {
    if (e instanceof ApiError && (e.status === 401 || e.status === 403)) router.replace("/reclaim-login"); else setError("RECLAIM could not be loaded. Check your connection and try again.");
  }), [router]);
  useEffect(() => { void load(); }, [load]);
  const tabs: [string, string, typeof Home][] = me ? [["/reclaim-portal", "Home", Home], ["/reclaim-portal/requests", "Requests", Briefcase],
    ...(me.can_offer || me.can_apply || me.account.provider_status === "pending" ? [[me.can_offer ? "/reclaim-portal/work" : "/reclaim-portal/offer", "Work", Wrench] as [string, string, typeof Home]] : []),
    ["/reclaim-portal/account", "Account", CircleUserRound]] : [];
  const current = (href: string) => href === "/reclaim-portal" ? path === href : path.startsWith(href);
  return <div className="rcl-theme rcl-portal rcl-app"><header><Link href="/reclaim-portal" aria-label="RECLAIM home"><Brand/></Link>{me && <div><span>{me.full_name}<small>{me.account.name !== me.full_name ? me.account.name : me.account.code}</small></span>
    <button type="button" onClick={() => void signOut().then(() => router.replace("/reclaim-login"))}><LogOut aria-hidden="true"/><span>Sign out</span></button></div>}</header>
    {tabs.length > 0 && <nav className="rcl-tabbar" aria-label="RECLAIM">{tabs.map(([href, label, Icon]) => <Link key={href} href={href} aria-current={current(href) ? "page" : undefined}><Icon aria-hidden="true"/>{label}</Link>)}</nav>}
    <main>{me ? <MeContext.Provider value={{me, reload: load}}>{children}</MeContext.Provider>
      : error ? <section className="rcl-card"><p role="alert">{error}</p><div><button type="button" className="button-primary" onClick={() => { setError(""); void load(); }}>Try again</button></div></section> : <p>Opening RECLAIM…</p>}</main></div>;
}

export function StatusBanner({me}: {me: Me}) {
  const {status, provider_status, status_text, review_note, role} = me.account;
  if (status === "suspended") return <div className="rcl-status is-suspended" role="status"><Clock aria-hidden="true"/><div><strong>{status_text}</strong>{review_note && <p>RECLAIM says: “{review_note}”</p>}</div></div>;
  if (provider_status === "pending" || provider_status === "returned" || provider_status === "rejected")
    return <div className={`rcl-status is-${provider_status}`} role="status"><Clock aria-hidden="true"/><div><strong>{status_text}</strong>{review_note && <p>RECLAIM says: “{review_note}”</p>}
      {provider_status !== "pending" && role === "owner" && <Link className="button-primary" href="/reclaim-portal/offer">Update my application</Link>}</div></div>;
  return null;
}

export function ReclaimPortal() { return <PortalFrame><PortalHome/></PortalFrame>; }

function PortalHome() {
  const {me} = usePortal();
  const groups = Object.entries(me.categories).map(([key, label]) => [label, me.services.filter(s => s.category === key)] as const).filter(([, list]) => list.length);
  return <><h1>Namaste, {me.full_name.split(" ")[0]}</h1>
    {!me.is_open && <p className="rcl-note">RECLAIM is not taking new requests at the moment.</p>}<StatusBanner me={me}/>
    <div className="rcl-actions">
      {me.can_request && me.is_open && <Link className="rcl-action is-main" href="/reclaim-portal/requests/new"><Plus aria-hidden="true"/><strong>Ask for a service</strong><span>Free to post. Checked providers send you a price.</span></Link>}
      <Link className="rcl-action" href="/reclaim-portal/requests"><Briefcase aria-hidden="true"/><strong>My requests</strong><span>Responses and chosen providers</span></Link>
      {me.can_offer && <Link className="rcl-action" href="/reclaim-portal/work"><Wrench aria-hidden="true"/><strong>Work for me</strong><span>Requests in your services and cities</span></Link>}
      {me.can_apply && me.account.provider_status === "none" && <Link className="rcl-action" href="/reclaim-portal/offer"><BadgeCheck aria-hidden="true"/><strong>Offer your services</strong><span>Priests, helpers and businesses: apply once, then respond to requests</span></Link>}
    </div>
    <h2>What you can ask for</h2>
    {groups.map(([label, list]) => <section key={label} className="rcl-group"><h3>{label}</h3><div className="rcl-grid">{list.map(s => <article key={s.id} className="rcl-card">
      <h4>{s.name}</h4><p>{s.description}</p><details><summary><ShieldCheck aria-hidden="true"/>Safety rules</summary><ul>{s.rules.map(r => <li key={r}>{r}</li>)}</ul></details></article>)}</div></section>)}
    <h2>Cities</h2><ul className="rcl-cities">{me.cities.map(x => <li key={x.id}><MapPin aria-hidden="true"/>{x.name}<small>{x.state}</small></li>)}</ul></>;
}
