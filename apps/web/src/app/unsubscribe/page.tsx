"use client";
/* Public page behind the unsubscribe link at the foot of every mailer. No sign-in; one click adds the address to the sender's
   do-not-contact list. The click is required so that link scanners in mail systems cannot unsubscribe people by opening the link. */
import {Suspense, useState} from "react";
import {useSearchParams} from "next/navigation";

function Unsubscribe() {
  const query = useSearchParams();
  const c = query.get("c") || "", e = query.get("e") || "", t = query.get("t") || "";
  const [done, setDone] = useState(false); const [error, setError] = useState(""); const [busy, setBusy] = useState(false);
  const complete = !!(c && e && t);
  async function confirm() {
    setBusy(true); setError("");
    try {
      const r = await fetch("/api/public/unsubscribe", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({c, e, t})});
      if (!r.ok) throw new Error((await r.json().catch(() => null))?.error?.message || "Please try again.");
      setDone(true);
    } catch (err) { setError(err instanceof Error ? err.message : "Please try again."); } finally { setBusy(false); }
  }
  return <main className="centered" style={{maxWidth: 560, margin: "10vh auto", padding: "0 20px", fontFamily: "inherit"}}>
    <section className="panel" style={{display: "grid", gap: 12}}>
      <h1 style={{margin: 0}}>Unsubscribe</h1>
      {!complete && <p role="alert">This unsubscribe link is incomplete. Reply to the email and ask to be removed instead.</p>}
      {error && <p role="alert">{error}</p>}
      {complete && (done
        ? <p role="status"><strong>Done.</strong> {e} will not receive any more of these emails.</p>
        : <><p>Stop sending emails to <strong>{e}</strong>?</p>
          <button className="button-primary" disabled={busy} onClick={() => void confirm()}>{busy ? "Saving…" : "Unsubscribe"}</button></>)}
    </section>
  </main>;
}

export default function UnsubscribePage() { return <Suspense fallback={null}><Unsubscribe /></Suspense>; }
