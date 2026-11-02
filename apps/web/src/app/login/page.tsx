"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const router = useRouter();
  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError("");
    try {
      const response = await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: email.trim(), password, client_name: "NexaHORECA Browser" }) });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error?.message || "Sign in could not be completed.");
      setPassword("");
      router.replace(result.user?.permissions?.includes('srm.portal')?'/supplier':result.user?.permissions?.includes("commerce.customer") ? "/shop" : "/dashboard");
    } catch (error) { setError(error instanceof Error ? error.message : "Cannot connect. Please try again."); }
    finally { setBusy(false); }
  }
  return <main className="login-page">
    <section className="login-story"><div className="brand"><span className="brand-mark">N</span><span>Nexa<span className="brand-light">HORECA</span></span></div><div><p className="eyebrow">ONE CONNECTED BUSINESS</p><h1>Every team.<br />One workspace.</h1><p>Bring sales, supply, fulfilment and finance together. Wherever your work takes you.</p><div className="story-line"><span>Sales</span><i /><span>Supply</span><i /><span>Delivery</span></div></div><small>Built for the way HORECA works.</small></section>
    <section className="login-panel"><form className="login-form" onSubmit={submit}><p className="eyebrow">WELCOME BACK</p><h2>Sign in to NexaHORECA</h2><p className="muted">Use your work account to open your workspace.</p><label htmlFor="email">Work email</label><input id="email" type="email" autoComplete="username" required maxLength={254} value={email} onChange={(event) => setEmail(event.target.value)} placeholder="you@company.com" /><label htmlFor="password">Password</label><input id="password" type="password" autoComplete="current-password" required maxLength={256} value={password} onChange={(event) => setPassword(event.target.value)} />{error && <p className="error-box" role="alert">{error}</p>}<button className="button-primary" type="submit" disabled={busy}>{busy ? "Signing in…" : "Sign in"}<span aria-hidden="true">→</span></button><p className="login-help">Need an account or help signing in?<br />Contact your system administrator.</p></form></section>
  </main>;
}

