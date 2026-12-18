"use client";
/* The places where at least one checked provider works, by state, with what they offer there; a request can start from one. */
import {useMemo, useState} from "react";
import Link from "next/link";
import {ArrowLeft, MapPin, Search} from "lucide-react";
import {PortalFrame, usePortal} from "./portal";
import {placeName, usePlaces} from "./pickers";

export function ReclaimPlaces() { return <PortalFrame><PlacesPage/></PortalFrame>; }

function PlacesPage() {
  const {me} = usePortal(); const all = usePlaces(); const [q, setQ] = useState("");
  const names = useMemo(() => Object.fromEntries(me.services.map(s => [s.id, s.name])), [me.services]);
  const served = useMemo(() => (all || []).filter(p => me.served[p.id]).sort((a, b) => a.state.localeCompare(b.state) || a.name.localeCompare(b.name)), [all, me.served]);
  const find = q.trim().toLowerCase();
  const shown = find ? served.filter(p => [p.name, p.district, p.state, p.parent, ...(p.aliases || []), ...me.served[p.id].map(id => names[id])].some(x => x?.toLowerCase().includes(find))) : served;
  const states = [...new Set(shown.map(p => p.state))];
  const canAsk = me.can_request && me.is_open;
  return <><Link className="button-text rcl-back" href="/reclaim-portal"><ArrowLeft aria-hidden="true"/>Home</Link>
    <h1>Places with providers</h1>
    <p className="muted">Places where at least one provider checked by SevaSutra works, and what they offer there.{canAsk && " Tap “Ask here” to start a request in that place."}</p>
    {!all && <p>Loading…</p>}
    {all && !served.length && <section className="rcl-card rcl-empty"><p>No provider works anywhere yet. SevaSutra lists a place once a checked provider works there.</p></section>}
    {served.length > 0 && <>
      <label className="rcl-findbox"><Search aria-hidden="true"/><input type="search" placeholder="Search a place, district, state or service" aria-label="Search places" value={q} onChange={e => setQ(e.target.value)}/></label>
      <p className="muted" role="status">{shown.length === served.length ? `${served.length} place${served.length === 1 ? "" : "s"} in ${states.length} state${states.length === 1 ? "" : "s"}.` : `${shown.length} of ${served.length} places match.`}</p>
      {states.map(state => <section key={state} className="rcl-card rcl-served"><h2>{state}</h2><ul>{shown.filter(p => p.state === state).map(p => {
        const offered = me.served[p.id].map(id => names[id]).filter(Boolean);
        return <li key={p.id}><MapPin aria-hidden="true"/><div><strong>{placeName(p)}</strong>{p.district && <small>{p.district} district</small>}
          <small className="rcl-served-what">{offered.join(", ")}</small></div>
          {canAsk && <Link className="button-secondary" href={`/reclaim-portal/requests/new?place=${p.id}`}>Ask here</Link>}</li>; })}</ul></section>)}
      {find && !shown.length && <p className="muted">No place with providers matches “{q.trim()}”.</p>}</>}</>;
}
