"use client";
/* Supplier portal sign-in: a separate entrance for supplier accounts (RFQs, quotations, purchase orders, invoices, auctions). */
import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";

const home = (permissions: string[] = []) => permissions.includes("srm.portal") ? "/supplier" : permissions.includes("commerce.customer") ? "/shop" : "/dashboard";

export default function SupplierLoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const router = useRouter();
  // Already signed in: go straight to the portal.
  useEffect(() => { let live = true; void api.me().then(u => { if (live) router.replace(home(u.permissions)); }).catch(() => undefined); return () => { live = false; }; }, [router]);
  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError("");
    try {
      const response = await fetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: email.trim(), password, client_name: "NexaHORECA Supplier Portal" }) });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error?.message || "Sign in could not be completed.");
      setPassword("");
      router.replace(home(result.user?.permissions));
    } catch (error) { setError(error instanceof Error ? error.message : "Cannot connect. Please try again."); }
    finally { setBusy(false); }
  }
  return <main className="login-page supplier-login">
    <section className="login-story"><div className="brand"><span className="brand-mark">N</span><span>Nexa<span className="brand-light">HORECA</span></span></div><div><p className="eyebrow">SUPPLIER PORTAL</p><h1>Quote, ship<br />and get paid.</h1><p>Answer RFQs and auctions, confirm purchase orders, send dispatch notes and track invoices and payments in one place.</p><div className="story-line"><span>Quote</span><i /><span>Deliver</span><i /><span>Get paid</span></div></div><small>For approved NexaHORECA suppliers.</small></section>
    <section className="login-panel"><form className="login-form" onSubmit={submit}><p className="eyebrow">SUPPLIER SIGN IN</p><h2>Sign in to the supplier portal</h2><p className="muted">Use the login your buyer created for your company.</p><label htmlFor="email">Email</label><input id="email" type="email" autoComplete="username" required maxLength={254} value={email} onChange={(event) => setEmail(event.target.value)} placeholder="you@supplier.com" /><label htmlFor="password">Password</label><input id="password" type="password" autoComplete="current-password" required maxLength={256} value={password} onChange={(event) => setPassword(event.target.value)} />{error && <p className="error-box" role="alert">{error}</p>}<button className="button-primary" type="submit" disabled={busy}>{busy ? "Signing in…" : "Sign in"}<span aria-hidden="true">→</span></button>
      <p className="login-help">Not a supplier yet? Ask your buyer for the supplier registration link.<br />Need help signing in? Contact your buyer at NexaHORECA.</p><p className="login-help"><Link href="/login">Staff sign in</Link></p></form></section>
  </main>;
}
