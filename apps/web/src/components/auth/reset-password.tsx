"use client";
/* Reset password: ask for a one-time link by email, then set a new password from the link. Styled as RECLAIM when opened from RECLAIM. */
import {useEffect, useState, type FormEvent, type ReactNode} from "react";
import Link from "next/link";
import {api} from "@/lib/api";
import {Brand, Problem} from "@/components/reclaim/portal";
import "@/components/reclaim/reclaim.css";

type For = "reclaim" | "horeca";
const signInPath = (f: For) => f === "reclaim" ? "/reclaim-login" : "/login";

function Frame({brand, children}: {brand: For; children: ReactNode}) {
  if (brand === "reclaim") return <div className="rcl-theme rcl-portal"><header><Link href="/reclaim-login" aria-label="SevaSutra sign in"><Brand/></Link></header><main className="rcl-narrow rcl-reset">{children}</main></div>;
  return <main className="login-page"><section className="login-story"><div className="brand"><span className="brand-mark">N</span><span>Nexa<span className="brand-light">HORECA</span></span></div></section>
    <section className="login-panel"><div className="login-form">{children}</div></section></main>;
}

export function ResetRequest({brand}: {brand: For}) {
  const [email, setEmail] = useState(""); const [sent, setSent] = useState(""); const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError(null);
    try { setSent((await api.request<{message: string}>("/auth/password-reset/request", "POST", {email: email.trim()})).message); } catch (x) { setError(x); } finally { setBusy(false); }
  }
  return <Frame brand={brand}><h1>Reset your password</h1>
    {sent ? <><p role="status" className="success-notice">{sent}</p><p className="muted">Check your spam folder if it does not arrive in a few minutes.</p><p><Link href={signInPath(brand)}>Back to sign in</Link></p></>
      : <form method="post" className="rcl-reset-form" onSubmit={e => void submit(e)}><p className="muted">Enter the email you sign in with. We will send you a link to set a new password.</p>
          <label>Email<input type="email" required maxLength={254} autoComplete="username" value={email} onChange={e => setEmail(e.target.value)}/></label>
          <Problem error={error}/><button className="button-primary" disabled={busy}>{busy ? "Sending…" : "Send reset link"}</button>
          <p className="muted"><Link href={signInPath(brand)}>Back to sign in</Link></p></form>}</Frame>;
}

export function ResetComplete({token, brand}: {token: string; brand: For}) {
  const [rule, setRule] = useState<{portal: For; password_rule: string; password_min_length: number} | null>(null); const [done, setDone] = useState<For | null>(null);
  const [password, setPassword] = useState(""); const [again, setAgain] = useState(""); const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false);
  useEffect(() => { void api.request<{portal: For; password_rule: string; password_min_length: number}>(`/auth/password-reset/${token}`).then(setRule).catch(setError); }, [token]);
  async function submit(e: FormEvent) {
    e.preventDefault(); setError(null);
    if (password !== again) { setError(new Error("The two passwords do not match.")); return; }
    setBusy(true);
    try { setDone((await api.request<{portal: For}>("/auth/password-reset/complete", "POST", {token, password})).portal); setPassword(""); setAgain(""); }
    catch (x) { setError(x); } finally { setBusy(false); }
  }
  const look = rule?.portal || brand;
  if (done) return <Frame brand={done}><h1>Password changed</h1><p role="status" className="success-notice">Your new password is set. For your safety you were signed out everywhere.</p>
    <Link className="button-primary" href={signInPath(done)}>Sign in</Link></Frame>;
  if (!rule) return <Frame brand={look}><h1>Set a new password</h1><Problem error={error}/>{error ? <p><Link href={`/reset-password${look === "reclaim" ? "?for=reclaim" : ""}`}>Ask for a new link</Link></p> : <p>Checking your link…</p>}</Frame>;
  return <Frame brand={look}><h1>Set a new password</h1>
    <form method="post" className="rcl-reset-form" onSubmit={e => void submit(e)}>
      <label>New password<input type="password" required minLength={rule.password_min_length} maxLength={128} autoComplete="new-password" value={password} onChange={e => setPassword(e.target.value)}/><small>{rule.password_rule}</small></label>
      <label>New password again<input type="password" required minLength={rule.password_min_length} maxLength={128} autoComplete="new-password" value={again} onChange={e => setAgain(e.target.value)}/></label>
      <Problem error={error}/><button className="button-primary" disabled={busy}>{busy ? "Saving…" : "Set new password"}</button></form></Frame>;
}
