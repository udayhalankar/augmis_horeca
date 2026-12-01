"use client";
import {useEffect, useMemo, useState} from "react";
import Link from "next/link";
import {BadgeCheck, CalendarClock, Gavel, MapPin, Radio, ShieldCheck, Timer, TrendingDown, Truck} from "lucide-react";
import {api} from "@/lib/api";
import {formatDate, formatMoney, formatNumber} from "@/lib/format";
import "./auction-board.css";
import {AuctionBoardTree, BoardToolbar, useGroupMode} from "./auction-board-tree";

export type Lot = {name: string; specifications: string; starting_price: string; current_lowest: string | null; next_bid_at_most: string; floor: string; step: string; items: {product: string; quantity: string; uom: string}[]};
export type Listing = {code: string; title: string; status: string; phase: string; opens_at: string; closes_at: string; timezone: string; required_on: string; payment_term?: string; delivery_area: string; category: string; bids: number; revision: number; lots: Lot[]; source?: string};
type Board = {store: {title: string; slug: string}; items: Listing[]; rules: {note: string}};

const PHASE: Record<string, {label: string; tone: string}> = {
  upcoming: {label: "Upcoming", tone: "info"}, waiting: {label: "Upcoming", tone: "info"}, scheduled: {label: "Upcoming", tone: "info"},
  live: {label: "Live now", tone: "live"}, paused: {label: "Paused", tone: "warning"}, closed: {label: "Closed", tone: "neutral"}, cancelled: {label: "Cancelled", tone: "neutral"},
};
export const group = (listing: Listing) => listing.phase === "live" || listing.phase === "paused" ? "live" : ["closed", "cancelled"].includes(listing.phase) || listing.status === "closed" ? "closed" : "upcoming";

function countdown(target: string, now: number) {
  const ms = new Date(target).getTime() - now;
  if (ms <= 0) return "00:00";
  const s = Math.floor(ms / 1000), d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  return d ? `${d}d ${pad(h)}h ${pad(m)}m` : h ? `${pad(h)}:${pad(m)}:${pad(sec)}` : `${pad(m)}:${pad(sec)}`;
}

export function AuctionBoard({slug}: {slug: string}) {
  const [board, setBoard] = useState<Board | null>(null);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState<"all" | "live" | "upcoming" | "closed">("all");
  const [now, setNow] = useState(() => Date.now());
  const [mode, setMode] = useGroupMode();
  const [expandAll, setExpandAll] = useState<{open: boolean; at: number} | null>(null);

  useEffect(() => {
    let live = true;
    const load = () => void api.request<Board>(`/public/auction-board/${encodeURIComponent(slug)}`).then(r => {if (live) {setBoard(r); setError("");}}).catch(e => {if (live) setError((e as Error).message);});
    load();
    const refresh = setInterval(load, 15000), tick = setInterval(() => setNow(Date.now()), 1000);
    return () => {live = false; clearInterval(refresh); clearInterval(tick);};
  }, [slug]);

  const counts = useMemo(() => {
    const items = board?.items || [];
    return {live: items.filter(i => group(i) === "live").length, upcoming: items.filter(i => group(i) === "upcoming").length, closed: items.filter(i => group(i) === "closed").length};
  }, [board]);
  const visible = (board?.items || []).filter(i => filter === "all" || group(i) === filter);
  const storeName = board?.store.title || "Business sourcing";

  return <div className="shop-site auction-board">
    <div className="shop-topbar"><div className="shop-container"><span><ShieldCheck aria-hidden="true"/>Open sourcing requests · only qualified suppliers can bid</span><nav aria-label="Board links"><Link href="/dashboard">Workspace</Link><Link href={`/shop/${slug}`}>Storefront</Link></nav></div></div>
    <header className="shop-header"><div className="shop-container">
      <Link href={`/auction-board/${slug}`} className="shop-brand" aria-label={`${storeName} auction board`}><span className="shop-brand-mark" aria-hidden="true">N</span><span className="shop-brand-text">Nexa<span>HORECA</span><small>{storeName} · Reverse auctions</small></span></Link>
      <div className="shop-search-spacer"/>
      <div className="shop-account"><Link className="button-secondary" href="/supplierlogin">Supplier login</Link><Link className="button-primary" href="/supplier/auctions">My auction invitations</Link></div>
    </div></header>

    <main className="shop"><div className="shop-container">
      <section className="board-hero">
        <div><p className="shop-hero-kicker">Reverse auction board</p><h1>Supply our open requirements</h1><p>Live and upcoming purchase requirements from our business storefront. Each bid must undercut the current lowest bid by the published step. Buyer identities are never disclosed.</p></div>
        <div className="board-stats">
          <div className="is-live"><Radio aria-hidden="true"/><strong>{counts.live}</strong><span>Live now</span></div>
          <div><CalendarClock aria-hidden="true"/><strong>{counts.upcoming}</strong><span>Upcoming</span></div>
          <div><Gavel aria-hidden="true"/><strong>{counts.closed}</strong><span>Recently closed</span></div>
        </div>
      </section>

      <div className="board-filters" role="group" aria-label="Filter auctions">{([["all", "All"], ["live", "Live now"], ["upcoming", "Upcoming"], ["closed", "Closed"]] as const).map(([key, label]) =>
        <button key={key} type="button" aria-pressed={filter === key} onClick={() => setFilter(key)}>{label}{key !== "all" && <span>{counts[key]}</span>}</button>)}</div>

      {error && <p role="alert" className="form-error">{error}</p>}
      {!board && !error && <p className="muted">Loading open requirements…</p>}
      {board && !visible.length && <section className="shop-empty"><Gavel aria-hidden="true"/><h2>No {filter === "all" ? "" : filter + " "}auctions right now</h2><p>New requirements appear here automatically. Check back soon.</p></section>}

      <BoardToolbar mode={mode} onMode={setMode} onExpand={setExpandAll}/>
      {mode === "list"
        ? <div className="board-list">{visible.map(listing => <BoardCard key={listing.code} listing={listing} now={now}/>)}</div>
        : <AuctionBoardTree items={visible} mode={mode} now={now} expandAll={expandAll}/>}

      <section className="board-how" aria-labelledby="board-how-title"><h2 id="board-how-title">How supplier bidding works</h2><ol>
        <li><BadgeCheck aria-hidden="true"/><strong>Get qualified</strong><span>Complete supplier onboarding for the matching supply category.</span></li>
        <li><CalendarClock aria-hidden="true"/><strong>Accept the invitation</strong><span>Qualified suppliers are invited automatically and confirm the terms before bidding opens.</span></li>
        <li><TrendingDown aria-hidden="true"/><strong>Bid lower than the lowest</strong><span>Each bid must be at least one step below the current lowest bid, and not below the floor.</span></li>
        <li><Truck aria-hidden="true"/><strong>Win and deliver</strong><span>The buyer confirms the award and issues a purchase order for delivery to the warehouse.</span></li>
      </ol></section>
    </div></main>

    <footer className="shop-footer"><div className="shop-footer-bottom"><div className="shop-container"><span>© {new Date().getFullYear()} {storeName}</span><span>Powered by NexaHORECA</span></div></div></footer>
  </div>;
}

export function BoardCard({listing, now}: {listing: Listing; now: number}) {
  const phase = PHASE[listing.phase] || PHASE[listing.status] || PHASE.upcoming;
  const state = group(listing);
  const target = state === "upcoming" ? listing.opens_at : listing.closes_at;
  return <article className={`board-card is-${state}`}>
    <header>
      <div><span className={`board-phase tone-${phase.tone}`}>{phase.label}</span>{listing.source === "customer" && <span className="board-source">Customer request</span>}<h2>{listing.category}</h2><small>{listing.code}{listing.revision > 1 ? ` · round ${listing.revision}` : ""}</small></div>
      {state !== "closed" && <div className="board-timer"><Timer aria-hidden="true"/><span>{state === "upcoming" ? "Opens in" : "Closes in"}</span><strong>{countdown(target, now)}</strong></div>}
    </header>
    <dl className="board-meta">
      <div><dt><MapPin aria-hidden="true"/>Deliver to</dt><dd>{listing.delivery_area}</dd></div>
      <div><dt><Truck aria-hidden="true"/>Required by</dt><dd>{formatDate(listing.required_on)}</dd></div>
      <div><dt><BadgeCheck aria-hidden="true"/>Payment terms</dt><dd>{listing.payment_term || "Fixed"}</dd></div>
      <div><dt><Gavel aria-hidden="true"/>Bidders</dt><dd>{listing.bids}</dd></div>
    </dl>
    <div className="board-lots table-scroll"><table>
      <thead><tr><th>Item</th><th className="is-num">Quantity</th><th className="is-num">Starting price</th><th className="is-num">Current lowest</th><th className="is-num">Next bid at most</th><th className="is-num">Floor</th></tr></thead>
      <tbody>{listing.lots.map(lot => <tr key={lot.name}>
        <td><strong>{lot.name}</strong><small>{lot.specifications}</small></td>
        <td className="is-num">{lot.items.map(i => `${formatNumber(i.quantity)} ${i.uom}`).join(", ")}</td>
        <td className="is-num">{formatMoney(lot.starting_price)}</td>
        <td className="is-num">{lot.current_lowest ? <span className="board-lowest"><TrendingDown aria-hidden="true"/>{formatMoney(lot.current_lowest)}</span> : <span className="muted">No bids yet</span>}</td>
        <td className="is-num">{state === "closed" ? "—" : formatMoney(lot.next_bid_at_most)}<small>step {formatMoney(lot.step)}</small></td>
        <td className="is-num">{formatMoney(lot.floor)}</td>
      </tr>)}</tbody>
    </table></div>
    <footer><p>Prices are lot totals, delivered, excluding GST. Only qualified, invited suppliers can bid.</p>{state !== "closed" && <Link className="button-primary" href="/supplier/auctions">Participate</Link>}</footer>
  </article>;
}
