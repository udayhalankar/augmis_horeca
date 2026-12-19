"use client";
/* Territory planner: proposes sales territories from pincode populations and shows them on a map.
   Each territory is one connected lot of pincodes inside a city with about the same number of people. */
import { useCallback, useEffect, useRef, useState } from "react";
import { Map as MapIcon, RefreshCw, Search, X } from "lucide-react";
import { api } from "@/lib/api";
import { DataTable } from "@/components/ui/data-table";
import "./market-data.css";

type CityRow = { city: string; code: string; grade: "A" | "B" | "C"; population: number; people_per_territory: number; planned: number;
  territories: number; covered_population: number; outlets: number; created_at: string | null };
type Territory = { id: string; code: string; name: string; grade: string; population: number; outlets: number; pincode_count: number;
  area_km2: number; latitude: number | null; longitude: number | null; colour: number; people_per_territory: number; pincodes: string[] };
type GenerateResult = { cities: number; territories: number; pincodes: number; cities_without_data: string[] };
type MapConfig = { tile_url: string };
type Hit = { city: string; code: string; name: string; match: string };
type Shape = { properties: { pincode: string; territory: string; office: string; people: number; outlets: number; approximate: boolean } };

const n = (v: number) => v.toLocaleString("en-IN");
const lakh = (v: number) => v >= 1e7 ? `${(v / 1e7).toFixed(2)} crore` : `${(v / 1e5).toFixed(1)} lakh`;
const COLOURS = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#8c564b", "#e377c2", "#17becf"];

export function TerritoryPlanner() {
  const [cities, setCities] = useState<CityRow[]>([]);
  const [source, setSource] = useState("");
  const [city, setCity] = useState("");
  const [items, setItems] = useState<Territory[]>([]);
  const [geojson, setGeojson] = useState<unknown>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [config, setConfig] = useState<MapConfig | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ text: string; failed?: boolean } | null>(null);
  const frame = useRef<HTMLIFrameElement>(null);
  const mapSection = useRef<HTMLElement>(null);
  const pending = useRef<string | null>(null);   // territory to select once its city has loaded
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<Hit[] | null>(null);

  const loadCities = useCallback(() => api.request<{ cities: CityRow[]; source: string }>("/market-data/territories/cities").then((r) => {
    setCities(r.cities); setSource(r.source);
    setCity((c) => c || r.cities.find((x) => x.territories > 0)?.city || "");
  }), []);

  useEffect(() => {
    let live = true;
    loadCities().catch((e: Error) => { if (live) setMessage({ text: e.message, failed: true }); });
    void api.request<MapConfig>("/locations/config").then((r) => { if (live) setConfig(r); }).catch(() => undefined);
    return () => { live = false; };
  }, [loadCities]);

  useEffect(() => {
    if (!city) return;
    let live = true;
    const q = encodeURIComponent(city);
    Promise.all([api.request<{ items: Territory[] }>(`/market-data/territories?city=${q}`), api.request<unknown>(`/market-data/territories/map?city=${q}`)])
      .then(([t, g]) => { if (live) { setItems(t.items); setGeojson(g); setSelected(pending.current); pending.current = null; } })
      .catch((e: Error) => { if (live) setMessage({ text: e.message, failed: true }); });
    return () => { live = false; };
  }, [city, cities]);

  // The map gets the outlines when the city changes; selecting a territory only restyles it.
  const selectedRef = useRef<string | null>(null);
  const sendShapes = useCallback(() => {
    if (config) frame.current?.contentWindow?.postMessage({ type: "configure", tile_url: config.tile_url, geojson, territories: items, selected: selectedRef.current }, window.location.origin);
  }, [config, geojson, items]);
  useEffect(() => { sendShapes(); }, [sendShapes]);
  useEffect(() => {
    selectedRef.current = selected;
    if (config) frame.current?.contentWindow?.postMessage({ type: "configure", tile_url: config.tile_url, selected }, window.location.origin);
  }, [config, selected]);
  useEffect(() => {
    const listener = (e: MessageEvent) => {
      if (e.origin !== window.location.origin || e.source !== frame.current?.contentWindow) return;
      const data = e.data as { type?: string; territory?: unknown };
      if (data.type === "ready") sendShapes();
      if (data.type === "select" && typeof data.territory === "string") { const t = data.territory; setSelected((s) => s === t ? null : t); }
    };
    window.addEventListener("message", listener);
    return () => window.removeEventListener("message", listener);
  }, [sendShapes]);

  useEffect(() => {
    const term = query.trim();
    if (term.length < 2) return;
    let live = true;
    const timer = window.setTimeout(() => {
      api.request<{ items: Hit[] }>(`/market-data/territories/search?q=${encodeURIComponent(term)}`)
        .then((r) => { if (live) setHits(r.items); }).catch((e: Error) => { if (live) setMessage({ text: e.message, failed: true }); });
    }, 300);
    return () => { live = false; window.clearTimeout(timer); };
  }, [query]);

  function choose(code: string, inCity: string) {
    if (inCity === city) setSelected(code);
    else { pending.current = code; setCity(inCity); }
    setHits(null); setQuery("");
    mapSection.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  async function generate() {
    if (cities.some((c) => c.territories > 0) && !window.confirm("Make a new plan? This replaces the territories proposed now.")) return;
    setBusy(true); setMessage(null);
    try {
      const r = await api.request<GenerateResult>("/market-data/territories/generate", "POST", {});
      setMessage({ text: `${n(r.territories)} territories proposed in ${n(r.cities)} cities, covering ${n(r.pincodes)} pincodes.${r.cities_without_data.length ? ` No pincode data for: ${r.cities_without_data.join(", ")}.` : ""}` });
      await loadCities();
    } catch (e) { setMessage({ text: (e as Error).message, failed: true }); }
    finally { setBusy(false); }
  }

  const current = cities.find((c) => c.city === city);
  const chosen = items.find((t) => t.code === selected);
  const shapes = ((geojson as { features?: Shape[] } | null)?.features ?? []).filter((f) => f.properties.territory === selected)
    .sort((a, b) => b.properties.people - a.properties.people);
  const made = cities.some((c) => c.territories > 0);

  return <div className="mkd-page">
    <div className="page-heading"><div><p className="eyebrow">SALES PLANNING</p><h1>Territory planner</h1>
      <p className="muted">Proposes sales territories: groups of neighbouring pincodes with about the same number of people. Grade A cities get one territory per 5 lakh people, grade B per 4 lakh, grade C per 3 lakh.</p></div></div>

    {made && <section className="panel tp-search" aria-labelledby="tp-find">
      <h2 id="tp-find"><Search aria-hidden="true" />Find a territory</h2>
      <input type="search" value={query} placeholder="Pincode, area or post office, territory code, or city" aria-label="Search territories"
        onChange={(e) => { setQuery(e.target.value); if (e.target.value.trim().length < 2) setHits(null); }} />
      {hits && (hits.length ? <ul className="tp-hits" aria-label="Matching territories">{hits.map((h) => <li key={h.code}>
        <button type="button" onClick={() => choose(h.code, h.city)}><strong>{h.code}</strong> {h.name}{h.match && <small>{h.match}</small>}</button></li>)}</ul>
        : <p className="muted mkd-small" role="status">No territory matches “{query.trim()}”.</p>)}
    </section>}

    <section className="panel" aria-labelledby="tp-plan">
      <div className="mkd-section-head"><h2 id="tp-plan">Cities</h2>
        <button type="button" className="button-primary" disabled={busy} onClick={() => void generate()}><RefreshCw aria-hidden="true" />{busy ? "Making the plan…" : made ? "Make a new plan" : "Make territory plan"}</button></div>
      <p className="muted mkd-small">Every city grows outwards from its head post office at the same time until it holds its population, so a big city does not swallow its neighbours. A pincode is never split, so a territory with one very crowded pincode can be larger than the target. {source}</p>
      {message && <p role={message.failed ? "alert" : "status"} className={message.failed ? "error-message" : "mkd-note"}>{message.text}</p>}
      <DataTable label="Cities"><thead><tr><th>City</th><th>Grade</th><th className="num">People (2026)</th><th className="num">People per territory</th><th className="num">Territories at that size</th><th className="num">Territories made</th><th className="num">People covered</th><th className="num">Restaurants</th></tr></thead>
        <tbody>{cities.map((c) => <tr key={c.city} className={c.city === city ? "is-selected" : undefined}>
          <td>{c.territories ? <button type="button" className="button-text" aria-pressed={c.city === city} onClick={() => setCity(c.city)}>{c.city}</button> : c.city}</td>
          <td>{c.grade}</td><td className="num">{lakh(c.population)}</td><td className="num">{lakh(c.people_per_territory)}</td><td className="num">{c.planned}</td>
          <td className="num">{c.territories || "—"}</td><td className="num">{c.territories ? lakh(c.covered_population) : "—"}</td><td className="num">{c.territories ? n(c.outlets) : "—"}</td></tr>)}</tbody></DataTable>
    </section>

    {current && current.territories > 0 && <section className="panel" aria-labelledby="tp-city" ref={mapSection}>
      <div className="mkd-section-head"><h2 id="tp-city"><MapIcon aria-hidden="true" />{current.city}: {items.length} territories</h2>
        <label className="tp-pick">City <select value={city} onChange={(e) => setCity(e.target.value)}>{cities.filter((c) => c.territories).map((c) => <option key={c.city}>{c.city}</option>)}</select></label></div>
      <iframe ref={frame} className="tp-map" title={`Map of ${current.city} territories`} src="/api/locations/map-assets/territories.html" referrerPolicy="strict-origin-when-cross-origin" />
      {chosen ? <div className="tp-detail" role="status" aria-label={`Territory ${chosen.code}`}>
        <div className="mkd-section-head"><h3><span className="tp-swatch" style={{ background: COLOURS[chosen.colour % COLOURS.length] }} aria-hidden="true" />{chosen.code} · {chosen.name}</h3>
          <button type="button" className="button-secondary" onClick={() => setSelected(null)}><X aria-hidden="true" />Close</button></div>
        <dl className="mkd-stats"><div><dt>People</dt><dd>{lakh(chosen.population)}</dd></div><div><dt>Target</dt><dd>{lakh(chosen.people_per_territory)}</dd></div>
          <div><dt>Restaurants</dt><dd>{n(chosen.outlets)}</dd></div><div><dt>Pincodes</dt><dd>{chosen.pincode_count}</dd></div><div><dt>Area</dt><dd>{n(Math.round(chosen.area_km2))} km²</dd></div></dl>
        <DataTable label={`Pincodes in ${chosen.code}`}><thead><tr><th>Pincode</th><th>Post office</th><th className="num">People</th><th className="num">Restaurants</th></tr></thead>
          <tbody>{shapes.map((f) => <tr key={f.properties.pincode}><td>{f.properties.pincode}</td><td>{f.properties.office}{f.properties.approximate ? <small className="muted"> (outline approximate)</small> : null}</td>
            <td className="num">{n(f.properties.people)}</td><td className="num">{n(f.properties.outlets)}</td></tr>)}</tbody></DataTable>
      </div> : <p className="muted mkd-small">Select a territory on the map or in the table to zoom in and see its pincodes.</p>}
      <DataTable label={`${current.city} territories`}><thead><tr><th>Territory</th><th>Name</th><th className="num">People</th><th className="num">Restaurants</th><th className="num">Area (km²)</th><th>Pincodes</th></tr></thead>
        <tbody>{items.map((t) => {
          const big = t.population > t.people_per_territory * 1.5, small = t.population < t.people_per_territory * 0.5;
          return <tr key={t.id} className={t.code === selected ? "is-selected" : undefined}>
            <td><button type="button" className="button-text tp-code" aria-pressed={t.code === selected} onClick={() => setSelected((s) => s === t.code ? null : t.code)}>
              <span className="tp-swatch" style={{ background: COLOURS[t.colour % COLOURS.length] }} aria-hidden="true" />{t.code}</button></td>
            <td>{t.name}</td>
            <td className="num">{lakh(t.population)}{big ? <small className="tp-flag"> large{t.pincode_count === 1 ? " (one pincode)" : ""}</small> : small ? <small className="tp-flag"> small</small> : null}</td>
            <td className="num">{n(t.outlets)}</td><td className="num">{n(Math.round(t.area_km2))}</td>
            <td className="tp-pins">{t.pincodes.join(", ")}</td></tr>;
        })}</tbody></DataTable>
    </section>}
  </div>;
}
