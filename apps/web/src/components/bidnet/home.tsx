"use client";
/* BIDNET home: the buyer dashboard from live data, and a map of every BIDNET screen. */
import Link from "next/link";
import {AlertTriangle, BellRing, FilePen, Gavel, LayoutGrid, Timer, TrendingDown} from "lucide-react";
import {StatusBadge, Metrics} from "@/components/ui/display";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {formatDateTime} from "@/lib/format";
import {BidnetPage} from "./shell";
import {AUCTION_STATUS, inr, num, pct, useLoad, type Overview} from "./common";

const STATUS_TONE: Record<string, "success" | "neutral" | "warning" | "info" | "accent" | "violet" | "danger"> = {live: "success", draft: "neutral", pending_approval: "warning",
  evaluation: "info", awarded: "accent", scheduled: "violet", approved: "violet", closed: "info", cancelled: "neutral", rejected: "danger"};

/** Every screen in the BIDNET scope (docs/bidnet), and where it lives. */
const SCREENS: {title: string; note: string; href: string; side: "Buyer" | "Supplier"}[] = [
  {title: "Buyer dashboard", note: "This page. Reports and exports are on Reverse auctions › Dashboard & reports.", href: "/bidnet", side: "Buyer"},
  {title: "Create auction", note: "Source PR / RFQ, lots, schedule, bid rules, extensions, savings baseline, approval.", href: "/auctions?new=auction", side: "Buyer"},
  {title: "Auction live · buyer view", note: "Live console: offers, price movement, pause / resume, extensions.", href: "/auctions", side: "Buyer"},
  {title: "Supplier comparison", note: "Weighted technical, commercial and delivery scoring; recommend award.", href: "/bidnet/evaluation", side: "Buyer"},
  {title: "Compare 2 suppliers", note: "Side by side: price, lines, terms, compliance, delivery and risk.", href: "/bidnet/evaluation", side: "Buyer"},
  {title: "PO / contract draft", note: "Header, commercial terms, line items, documents, submit for approval.", href: "/bidnet/contracts", side: "Buyer"},
  {title: "Contract approval workflow", note: "Stage-by-stage approval, comments, versions and version compare.", href: "/bidnet/contracts/approval", side: "Buyer"},
  {title: "Disputes & clarifications", note: "Threads with reply deadlines, internal notes, change requests.", href: "/bidnet/disputes", side: "Buyer"},
  {title: "Buyer team & roles", note: "Team members, what each role may do, approvers and limits.", href: "/bidnet/team", side: "Buyer"},
  {title: "Sourcing rules", note: "Bid validity, deposits, supplier response time, award to next bidder, deviations: company, buyer and auction levels.", href: "/bidnet/rules", side: "Buyer"},
  {title: "Approval chain builder", note: "Swimlanes, parallel approvals and conditions such as amount or category.", href: "/bidnet/approval-chains", side: "Buyer"},
  {title: "Supplier dashboard", note: "Invitations, live auctions, results, tasks, questions and disputes. Suppliers see it after signing in.", href: "/bidnet/supplier", side: "Supplier"},
  {title: "Auction live · supplier view", note: "Bidding room with own rank, best price and bid history.", href: "/supplier/auctions", side: "Supplier"},
  {title: "Place bid (single total or line items)", note: "In the bidding room: a price for each lot, totals and minimum-step checks.", href: "/supplier/auctions", side: "Supplier"},
  {title: "Supplier acceptance of PO", note: "Accept with the signed copy, or reject with a reason; response history.", href: "/bidnet/supplier", side: "Supplier"},
];

export function BidnetHome() {
  const {data, error} = useLoad<Overview>("/bidnet/overview");
  const auctions = data?.auctions ?? [];
  const closed = auctions.filter(a => a.best && ["closed", "evaluation", "awarded"].includes(a.status));
  const saved = closed.reduce((s, a) => s + (num(a.starting_price) - num(a.best)), 0);
  const base = closed.reduce((s, a) => s + num(a.starting_price), 0);
  const count = (status: string) => auctions.filter(a => a.status === status).length;
  return <BidnetPage back={false} title="BIDNET" intro="Reverse auctions for HORECA buying: plan the event, run it live, compare suppliers, award, and carry the result through PO, contract and supplier acceptance.">
    <ErrorMessage error={error}/>
    <Metrics label="BIDNET summary" items={[
      {label: "Live now", value: count("live"), icon: Gavel, tone: "success"},
      {label: "Draft auctions", value: count("draft"), icon: FilePen},
      {label: "Awaiting approval", value: count("pending_approval") + (data?.contracts.pending_approval ?? 0), icon: Timer, tone: "warning", hint: `${count("pending_approval")} auctions · ${data?.contracts.pending_approval ?? 0} contracts`},
      {label: "In evaluation", value: count("evaluation") + count("closed"), icon: LayoutGrid, tone: "info"},
      {label: "Savings on closed auctions", value: base ? `${inr(saved)} · ${pct(saved / base * 100)}` : "—", icon: TrendingDown, tone: "accent", hint: "Against starting prices"},
    ]}/>
    <div className="bn-grid">
      <section className="bn-card" aria-labelledby="bn-active"><h2 id="bn-active"><Gavel aria-hidden="true"/>Auctions</h2>
        {data && !auctions.length && <p className="bn-muted">No auctions yet.</p>}
        <ul className="bn-list">{auctions.filter(a => a.status !== "draft").slice(0, 12).map(a => <li key={a.id}><span><strong>{a.title}</strong>
          <small>{a.code} · {a.suppliers} suppliers · {a.bids} bids{a.best ? ` · best ${inr(a.best)} of ${inr(a.starting_price)}` : ` · starts at ${inr(a.starting_price)}`}{a.closes_at ? ` · closes ${formatDateTime(a.closes_at)}` : ""}</small></span>
          <span className="bn-actions"><StatusBadge status={a.status} tone={STATUS_TONE[a.status]}>{AUCTION_STATUS[a.status] ?? a.status}</StatusBadge>
            {["closed", "evaluation", "awarded"].includes(a.status) && <Link href={`/bidnet/evaluation?auction=${a.id}`}>Evaluate</Link>}</span></li>)}</ul>
        <div className="bn-actions"><Link className="button-primary" href="/auctions?new=auction">Create auction</Link><Link className="button-secondary" href="/auctions">Open auction register</Link></div>
      </section>
      <section className="bn-card" aria-labelledby="bn-drafts"><h2 id="bn-drafts"><FilePen aria-hidden="true"/>Draft auctions</h2>
        {data && !count("draft") && <p className="bn-muted">No drafts.</p>}
        <ul className="bn-list">{auctions.filter(a => a.status === "draft").map(d => <li key={d.id}><span><strong>{d.title}</strong><small>{d.code} · {d.owner}</small></span><span className="bn-muted">{inr(d.starting_price)}</span></li>)}</ul>
      </section>
      <section className="bn-card" aria-labelledby="bn-alerts"><h2 id="bn-alerts"><BellRing aria-hidden="true"/>Alerts &amp; tasks</h2>
        {data && !data.alerts.length && <p className="bn-muted">Nothing needs you right now.</p>}
        <ul className="bn-list">{data?.alerts.map(a => <li key={a.text}><span>{a.tone === "danger" && <AlertTriangle aria-hidden="true" style={{width: 14, height: 14, color: "var(--red-600)", marginRight: 6}}/>}<Link href={a.href}>{a.text}</Link></span>
          <StatusBadge status={a.tone} tone={a.tone}>{a.tone === "danger" ? "Overdue" : a.tone === "warning" ? "Reply" : "To do"}</StatusBadge></li>)}</ul>
        {data && <p className="bn-muted">Contracts: {data.contracts.draft} draft · {data.contracts.pending_approval} in approval · {data.contracts.sent} with suppliers · {data.contracts.accepted} accepted. Open threads: {data.open_cases}.</p>}
      </section>
    </div>
    <section className="bn-card" aria-labelledby="bn-screens"><h2 id="bn-screens"><LayoutGrid aria-hidden="true"/>All BIDNET screens</h2>
      {(["Buyer", "Supplier"] as const).map(side => <div key={side}><h3 className="bn-muted" style={{margin: "8px 0"}}>{side} side</h3>
        <div className="bn-screens">{SCREENS.filter(s => s.side === side).map(s => <Link key={s.title} className="bn-screen" href={s.href}>
          <strong>{s.title}</strong><small>{s.note}</small></Link>)}</div></div>)}
    </section>
  </BidnetPage>;
}
