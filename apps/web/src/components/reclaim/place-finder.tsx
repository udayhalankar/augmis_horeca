"use client";
/* RECLAIM › finding a village, area or temple on the map (OpenStreetMap) so a suggested place is spelt as it is known and has its real position. */
import {useState} from "react";
import {Check, MapPin, Search} from "lucide-react";
import {api} from "@/lib/api";
import {IconTile} from "./look";

export type Found = {name: string; kind: "town" | "area"; type: string; district: string; state: string; latitude: number; longitude: number; map_ref: string;
  near_id: string | null; near: string; near_km: number | null; listed: boolean; listed_id: string | null; listed_name: string};

const where = (f: Found) => [f.type && f.type[0].toUpperCase() + f.type.slice(1), [f.district, f.state].filter(Boolean).join(", ")].filter(Boolean).join(" · ");

/** A search box that asks the map, and the places it finds. Searching happens on the button (or Enter), not while typing.
 *  Choosing the picked place again lets it go. A place already listed is not suggested again: choosing it adds it to your places (onListed). */
export function PlaceFinder({onPick, picked, onOff, onListed, mine = []}: {onPick: (f: Found | null) => void; picked: Found | null; onOff: () => void;
    onListed: (f: Found) => void; mine?: string[]}) {
  const [q, setQ] = useState(""); const [items, setItems] = useState<Found[] | null>(null); const [busy, setBusy] = useState(false); const [problem, setProblem] = useState("");
  async function find() {
    if (q.trim().length < 3) { setProblem("Type at least 3 letters."); return; }
    setBusy(true); setProblem("");
    try { setItems((await api.request<{items: Found[]}>(`/reclaim/portal/places/lookup?q=${encodeURIComponent(q.trim())}`)).items); }
    catch (x) { const code = (x as {code?: string}).code; if (code === "map_search_off") onOff(); setProblem(x instanceof Error ? x.message : "The map search did not work."); setItems(null); }
    finally { setBusy(false); }
  }
  return <div className="rcl-finder">
    <label htmlFor="place-q" className="rcl-picker-label">Find it on the map</label>
    <div className="rcl-finder-search"><Search aria-hidden="true"/><input id="place-q" type="search" value={q} maxLength={100} placeholder="e.g. Mochemad, Sateri temple Aravali"
      onChange={e => { setQ(e.target.value); setProblem(""); }} onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); void find(); } }}/>
      <button type="button" className="button-secondary" disabled={busy} onClick={() => void find()}>{busy ? "Searching…" : "Search"}</button></div>
    {problem && <p className="rcl-warn" role="alert">{problem}</p>}
    {items && (items.length ? <ul className="rcl-found">{items.map(f => { const on = picked?.map_ref === f.map_ref && picked.name === f.name;
      const have = !!f.listed_id && mine.includes(f.listed_id);
      return <li key={`${f.map_ref}-${f.name}`}><button type="button" aria-pressed={f.listed ? undefined : on} className={on ? "is-on" : f.listed ? "is-listed" : ""}
          onClick={() => f.listed ? onListed(f) : onPick(on ? null : f)}>
        <IconTile icon={MapPin} tone="teal"/><span><strong>{f.name}</strong><small>{where(f)}</small>
          <small className={f.listed ? "rcl-found-listed" : ""}>{f.listed ? (have ? `Listed as ${f.listed_name}: already one of your places` : `Listed as ${f.listed_name}: tap to add it to your places`)
            : on ? "Chosen: tap again to choose another" : f.near && f.near_km !== null ? `${f.near_km} km from ${f.near}` : ""}</small></span>
        {on && <Check aria-hidden="true"/>}</button></li>; })}</ul>
      : <p className="muted">Nothing found on the map for “{q}”. Try another spelling, or type it in below.</p>)}
  </div>;
}

/** A small OpenStreetMap view with a pin, to check the place is the right one. */
export function MapPreview({lat, lng, name}: {lat: number; lng: number; name: string}) {
  const d = 0.03; const bbox = [lng - d, lat - d * 0.7, lng + d, lat + d * 0.7].map(x => x.toFixed(5)).join(",");
  return <figure className="rcl-map">
    <iframe title={`Map showing ${name}`} loading="lazy" referrerPolicy="no-referrer" src={`https://www.openstreetmap.org/export/embed.html?bbox=${bbox}&layer=mapnik&marker=${lat},${lng}`}/>
    <figcaption>{name} · <a href={`https://www.openstreetmap.org/?mlat=${lat}&mlon=${lng}#map=15/${lat}/${lng}`} target="_blank" rel="noreferrer">Open larger map</a> · © OpenStreetMap contributors</figcaption>
  </figure>;
}
