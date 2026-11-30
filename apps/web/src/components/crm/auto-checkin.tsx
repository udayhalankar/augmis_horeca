"use client";
/* Automatic visit check-in: watches GPS while the field day is open, recognises the assigned prospect/customer
   the executive is standing at, and checks in with one tap. The visit editor then records the summary. */
import {useEffect, useRef, useState} from "react";
import {Crosshair, LocateFixed, MapPin, MapPinOff, Navigation, UserCheck} from "lucide-react";
import type {CRMPosition, CRMRecord} from "@nexahoreca/api-client";
import {api} from "@/lib/api";
import "./auto-checkin.css";

type Match = {kind: "prospect" | "customer"; id: string; name: string; place: string; distance_metres: number; within_radius: boolean};
type Nearby = {radius_metres: number; accuracy_metres: number; matches: Match[]};

function metres(a: CRMPosition, b: CRMPosition) {
  const r = 6371000, rad = Math.PI / 180, dLat = (b.latitude - a.latitude) * rad, dLon = (b.longitude - a.longitude) * rad;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a.latitude * rad) * Math.cos(b.latitude * rad) * Math.sin(dLon / 2) ** 2;
  return 2 * r * Math.asin(Math.sqrt(h));
}

export function AutoCheckIn({plans, onCheckedIn, onError}: {plans: CRMRecord[]; onCheckedIn: (name: string) => Promise<void>; onError: (e: unknown) => void}) {
  const [position, setPosition] = useState<CRMPosition | null>(null);
  const [nearby, setNearby] = useState<Nearby | null>(null);
  const [problem, setProblem] = useState<"" | "denied" | "unavailable" | "unsupported">("");
  const [lookupError, setLookupError] = useState("");
  const [dismissed, setDismissed] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const last = useRef<{at: number; pos: CRMPosition} | null>(null);

  useEffect(() => {
    if (!navigator.geolocation) { queueMicrotask(() => setProblem("unsupported")); return; }
    const watch = navigator.geolocation.watchPosition(p => {
      const pos = {latitude: p.coords.latitude, longitude: p.coords.longitude, accuracy_metres: p.coords.accuracy, captured_at: new Date(p.timestamp).toISOString()};
      setProblem(""); setPosition(pos);
      const prev = last.current;   // look up again only after moving ~25 m or every minute
      if (prev && Date.now() - prev.at < 60000 && metres(prev.pos, pos) < 25) return;
      last.current = {at: Date.now(), pos};
      void api.request<Nearby>("/crm/visits/nearby", "POST", pos).then(r => { setNearby(r); setLookupError(""); }).catch(e => setLookupError((e as Error).message));
    }, e => setProblem(e.code === 1 ? "denied" : "unavailable"), {enableHighAccuracy: true, maximumAge: 10000, timeout: 30000});
    return () => navigator.geolocation.clearWatch(watch);
  }, []);

  const here = nearby?.matches.find(m => m.within_radius && !dismissed.includes(m.id));
  const others = (nearby?.matches || []).filter(m => m !== here).slice(0, 3);

  async function checkIn(match: Match) {
    if (!position) return;
    setBusy(true);
    try {
      const plan = plans.find(p => String(p.values.kind) === "visit" && String(match.kind === "prospect" ? p.values.prospect_id : p.values.customer_id) === match.id);
      // A fresh fix is required by the server; reuse the watched one if it is recent, else ask for a new one.
      const fresh = Date.now() - new Date(position.captured_at).getTime() < 20000 ? position : await new Promise<CRMPosition>((resolve, reject) => navigator.geolocation.getCurrentPosition(
        p => resolve({latitude: p.coords.latitude, longitude: p.coords.longitude, accuracy_metres: p.coords.accuracy, captured_at: new Date(p.timestamp).toISOString()}), reject, {enableHighAccuracy: true, maximumAge: 0, timeout: 15000}));
      await api.crmStartVisit({command_id: crypto.randomUUID(), position: fresh, planned_location_id: null, exception_reason: "",
        prospect_id: match.kind === "prospect" ? match.id : null, customer_id: match.kind === "customer" ? match.id : null, work_plan_id: plan?.id || null});
      await onCheckedIn(match.name);
    } catch (e) { onError(e); } finally { setBusy(false); }
  }

  return <section className="panel acx" aria-live="polite">
    <header className="acx-head">
      <span className={`acx-pulse ${problem ? "is-off" : position ? "is-on" : ""}`}>{problem ? <MapPinOff aria-hidden="true"/> : <LocateFixed aria-hidden="true"/>}</span>
      <div><h2>Automatic check-in</h2><p>{problem ? "Location is not available." : position ? `Location live · accurate to ±${Math.round(position.accuracy_metres)} m${nearby ? ` · check-in radius ${nearby.radius_metres} m` : ""}` : "Finding your location…"}</p></div>
    </header>

    {problem === "denied" && <div className="acx-help">
      <strong>Your browser is blocking location for this site.</strong>
      <ol><li>Click the icon at the left of the address bar → <b>Permissions</b> → set <b>Access your location</b> to <b>Allow</b> (or clear the block), then reload.</li>
        <li>On Windows: <b>Settings › Privacy & security › Location</b> → turn on <b>Location services</b> and <b>Let desktop apps access your location</b>.</li>
        <li>On a phone: allow location for the browser in the phone settings.</li></ol>
      <p>Laptops without GPS locate by Wi-Fi and are often too inaccurate for check-in; use a phone in the field.</p>
    </div>}
    {problem === "unavailable" && <p className="acx-warn">Your device could not determine its location. Check that location services are on and move to open sky.</p>}
    {problem === "unsupported" && <p className="acx-warn">This browser does not support location.</p>}
    {lookupError && <p className="acx-warn">{lookupError}</p>}

    {!problem && here && <div className="acx-match">
      <span className="acx-match-icon"><UserCheck aria-hidden="true"/></span>
      <div><small>You are at</small><strong>{here.name}</strong><span>{here.kind === "customer" ? "Customer" : "Prospect"}{here.place ? ` · ${here.place}` : ""} · {here.distance_metres} m away</span></div>
      <div className="acx-actions"><button type="button" className="button-secondary" disabled={busy} onClick={() => setDismissed([...dismissed, here.id])}>Not here</button>
        <button type="button" className="button-primary" disabled={busy} onClick={() => void checkIn(here)}><MapPin aria-hidden="true"/>{busy ? "Checking in…" : `Check in at ${here.name}`}</button></div>
    </div>}
    {!problem && nearby && !here && <p className="acx-none"><Crosshair aria-hidden="true"/>No assigned prospect or customer within {nearby.radius_metres} m of you. Check-in will be offered automatically when you arrive.</p>}
    {!problem && others.length > 0 && <ul className="acx-near" aria-label="Other nearby accounts">{others.map(m => <li key={m.id}><Navigation aria-hidden="true"/><span><strong>{m.name}</strong><small>{m.kind === "customer" ? "Customer" : "Prospect"}{m.place ? ` · ${m.place}` : ""}</small></span><em>{m.distance_metres >= 1000 ? `${(m.distance_metres / 1000).toFixed(1)} km` : `${m.distance_metres} m`}</em>
      {m.within_radius && <button type="button" className="button-text" disabled={busy} onClick={() => void checkIn(m)}>Check in</button>}</li>)}</ul>}
  </section>;
}
