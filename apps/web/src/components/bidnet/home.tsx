"use client";
/* BIDNET home: the buyer dashboard (sample data) and a map of every BIDNET screen, built or in preview. */
import Link from "next/link";
import {AlertTriangle, BellRing, FilePen, Gavel, LayoutGrid, Timer, TrendingDown} from "lucide-react";
import {StatusBadge, Metrics} from "@/components/ui/display";
import {BidnetPage} from "./shell";
import {ALERTS, AUCTIONS, DRAFTS, inr, pct} from "./demo";

const STATUS_LABEL: Record<string, string> = {live: "Live", draft: "Draft", pending_approval: "Pending approval", evaluation: "Evaluation", awarded: "Awarded", scheduled: "Scheduled"};
const STATUS_TONE = {live: "success", draft: "neutral", pending_approval: "warning", evaluation: "info", awarded: "accent", scheduled: "violet"} as const;

/** Every screen in the BIDNET scope (docs/bidnet), and where it lives. */
const SCREENS: {title: string; note: string; href: string; built: boolean; side: "Buyer" | "Supplier"}[] = [
  {title: "Buyer dashboard", note: "This page. Reports and exports are on Reverse auctions › Dashboard & reports.", href: "/bidnet", built: false, side: "Buyer"},
  {title: "Create auction", note: "Source PR / RFQ, lots, schedule, bid rules, extensions, savings baseline, approval.", href: "/auctions?new=auction", built: true, side: "Buyer"},
  {title: "Auction live · buyer view", note: "Live console: offers, price movement, pause / resume, extensions.", href: "/auctions", built: true, side: "Buyer"},
  {title: "Supplier comparison", note: "Weighted technical, commercial and delivery scoring; recommend award.", href: "/bidnet/evaluation", built: false, side: "Buyer"},
  {title: "Compare 2 suppliers", note: "Side by side: price, lines, terms, compliance, delivery and risk.", href: "/bidnet/compare", built: false, side: "Buyer"},
  {title: "PO / contract draft", note: "Header, commercial terms, line items, documents, submit for approval.", href: "/bidnet/contracts", built: false, side: "Buyer"},
  {title: "Contract approval workflow", note: "Stage-by-stage approval, comments, versions and version compare.", href: "/bidnet/contracts/approval", built: false, side: "Buyer"},
  {title: "Disputes & clarifications", note: "Threads with reply deadlines, internal notes, change requests.", href: "/bidnet/disputes", built: false, side: "Buyer"},
  {title: "Buyer team & roles", note: "Team members, what each role may do, approvers and limits.", href: "/bidnet/team", built: false, side: "Buyer"},
  {title: "Approval chain builder", note: "Swimlanes, parallel approvals and conditions such as amount or category.", href: "/bidnet/approval-chains", built: false, side: "Buyer"},
  {title: "Supplier dashboard", note: "Invitations, live auctions, results, tasks and alerts.", href: "/bidnet/supplier", built: false, side: "Supplier"},
  {title: "Auction live · supplier view", note: "Bidding room with own rank, best price and bid history.", href: "/supplier/auctions", built: true, side: "Supplier"},
  {title: "Place bid (single total)", note: "In the bidding room; a basket auction has one lot for the whole order.", href: "/supplier/auctions", built: true, side: "Supplier"},
  {title: "Place bid · line items", note: "In the bidding room: a price for each lot, totals and minimum-step checks.", href: "/supplier/auctions", built: true, side: "Supplier"},
  {title: "Supplier acceptance of PO", note: "Accept or reject the PO, exceptions, signed copy, response history.", href: "/bidnet/supplier/po", built: false, side: "Supplier"},
];

export function BidnetHome() {
  const live = AUCTIONS.filter(a => a.status === "live");
  const closed = AUCTIONS.filter(a => a.best);
  const saved = closed.reduce((s, a) => s + (a.start - (a.best ?? a.start)), 0);
  const base = closed.reduce((s, a) => s + a.start, 0);
  return <BidnetPage back={false} title="BIDNET" intro="Reverse auctions for HORECA buying: plan the event, run it live, compare suppliers, award, and carry the result through PO, contract and supplier acceptance.">
    <Metrics label="BIDNET summary" items={[
      {label: "Live now", value: live.length, icon: Gavel, tone: "success"},
      {label: "Drafts", value: DRAFTS.length, icon: FilePen},
      {label: "Awaiting approval", value: AUCTIONS.filter(a => a.status === "pending_approval").length + 1, icon: Timer, tone: "warning", hint: "1 auction and 1 contract"},
      {label: "In evaluation", value: AUCTIONS.filter(a => a.status === "evaluation").length, icon: LayoutGrid, tone: "info"},
      {label: "Savings on closed auctions", value: `${inr(saved)} · ${pct(saved / base * 100)}`, icon: TrendingDown, tone: "accent", hint: "Against starting prices"},
    ]}/>
    <div className="bn-grid">
      <section className="bn-card" aria-labelledby="bn-active"><h2 id="bn-active"><Gavel aria-hidden="true"/>Auctions</h2>
        <ul className="bn-list">{AUCTIONS.map(a => <li key={a.code}><span><strong>{a.title}</strong><small>{a.code} · {a.category} · {a.closes}{a.best ? ` · best ${inr(a.best)}` : ""}</small></span>
          <span className="bn-actions"><StatusBadge status={a.status} tone={STATUS_TONE[a.status]}>{STATUS_LABEL[a.status]}</StatusBadge>
            {a.status === "evaluation" && <Link href="/bidnet/evaluation">Evaluate</Link>}</span></li>)}</ul>
        <div className="bn-actions"><Link className="button-primary" href="/auctions?new=auction">Create auction</Link><Link className="button-secondary" href="/auctions">Open auction register</Link></div>
      </section>
      <section className="bn-card" aria-labelledby="bn-drafts"><h2 id="bn-drafts"><FilePen aria-hidden="true"/>Draft auctions</h2>
        <ul className="bn-list">{DRAFTS.map(d => <li key={d.title}><span><strong>{d.title}</strong><small>{d.category} · {d.owner} · {d.edited}</small></span><span className="bn-muted">{inr(d.start)}</span></li>)}</ul>
      </section>
      <section className="bn-card" aria-labelledby="bn-alerts"><h2 id="bn-alerts"><BellRing aria-hidden="true"/>Alerts &amp; tasks</h2>
        <ul className="bn-list">{ALERTS.map(a => <li key={a.text}><span>{a.tone === "danger" && <AlertTriangle aria-hidden="true" style={{width: 14, height: 14, color: "var(--red-600)", marginRight: 6}}/>}<Link href={a.href}>{a.text}</Link></span>
          <StatusBadge status={a.tone} tone={a.tone}>{a.tone === "danger" ? "Overdue" : a.tone === "warning" ? "Soon" : "To do"}</StatusBadge></li>)}</ul>
      </section>
    </div>
    <section className="bn-card" aria-labelledby="bn-screens"><h2 id="bn-screens"><LayoutGrid aria-hidden="true"/>All BIDNET screens</h2>
      <p className="bn-muted"><span className="bn-tag is-built">Built</span> works with real data today. <span className="bn-tag is-preview">Preview</span> is a front-end preview with sample data; its backend comes next.</p>
      {(["Buyer", "Supplier"] as const).map(side => <div key={side}><h3 className="bn-muted" style={{margin: "8px 0"}}>{side} side</h3>
        <div className="bn-screens">{SCREENS.filter(s => s.side === side).map(s => <Link key={s.title} className="bn-screen" href={s.href}>
          <strong>{s.title}<span className={`bn-tag ${s.built ? "is-built" : "is-preview"}`}>{s.built ? "Built" : "Preview"}</span></strong><small>{s.note}</small></Link>)}</div></div>)}
    </section>
  </BidnetPage>;
}
