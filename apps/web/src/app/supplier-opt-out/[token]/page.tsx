"use client";
/* Public page behind the opt-out link in a supplier invitation. One click, no sign-in, and the choice is permanent. */
import {use, useEffect, useState} from "react";

type Info = {from: string; supplier: string; opted_out: boolean};

export default function SupplierOptOut({params}: {params: Promise<{token: string}>}) {
  const {token} = use(params);
  const [info, setInfo] = useState<Info | null>(null); const [error, setError] = useState(""); const [busy, setBusy] = useState(false);
  useEffect(() => { void fetch(`/api/public/supplier-invites/${encodeURIComponent(token)}`).then(async r => { if (!r.ok) throw new Error("This link is not valid."); setInfo(await r.json()); }).catch(e => setError(e.message)); }, [token]);
  async function optOut() {
    setBusy(true);
    try { const r = await fetch(`/api/public/supplier-invites/${encodeURIComponent(token)}/opt-out`, {method: "POST", headers: {"Content-Type": "application/json"}, body: "{}"}); if (!r.ok) throw new Error("Please try again."); setInfo(i => i && {...i, opted_out: true}); }
    catch (e) { setError(e instanceof Error ? e.message : "Please try again."); } finally { setBusy(false); }
  }
  return <main className="centered" style={{maxWidth: 560, margin: "10vh auto", padding: "0 20px", fontFamily: "inherit"}}>
    <section className="panel" style={{display: "grid", gap: 12}}>
      <h1 style={{margin: 0}}>Supplier invitations</h1>
      {error && <p role="alert">{error}</p>}
      {!info && !error && <p>Loading…</p>}
      {info && (info.opted_out
        ? <p role="status"><strong>Done.</strong> {info.from} will not send {info.supplier} any more supplier invitations.</p>
        : <><p>{info.from} invited <strong>{info.supplier}</strong> to register as a supplier. If you do not want to receive invitations from {info.from}, confirm below and we will not contact you again.</p>
          <button className="button-primary" disabled={busy} onClick={() => void optOut()}>{busy ? "Saving…" : "Do not contact us again"}</button></>)}
    </section>
  </main>;
}
