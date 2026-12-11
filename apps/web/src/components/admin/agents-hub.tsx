"use client";
/* Administration › AI agents: every automated agent in one place, with the AI connection they share. */
import {useEffect, useState} from "react";
import Link from "next/link";
import {ArrowRight, Bot, Handshake, Megaphone, Radar, Truck, type LucideIcon} from "lucide-react";
import {api} from "@/lib/api";
import "./agents-hub.css";

type Status = {ai_configured: boolean; provider: "openai" | "anthropic" | "gemini" | null; model: string; embeddings: boolean; pictures: boolean; image_model: string; scheduler_enabled: boolean};
type Agent = {id: string; name: string; icon: LucideIcon; summary: string; does: string[]; href?: string};

const AGENTS: Agent[] = [
  {id: "competitor-watch", name: "Competitor watch", icon: Radar, href: "/admin/agents/competitor-watch",
    summary: "Collects competitor product facts and prices on a schedule, politely and within each site's rules.",
    does: ["Price watch with changes and our matching product", "New-product drafts in our own words, approved in the product editor", "Manual prices and CSV import for sites it cannot read"]},
  {id: "supplier-finder", name: "Supplier finder", icon: Truck, href: "/admin/agents/supplier-finder",
    summary: "Finds suppliers by category and area, then checks each company's own website for GSTIN, FSSAI licence, certifications and business contacts.",
    does: ["Every fact links to the page it came from; GSTINs are checked with the official check digit", "Leads are scored with plain reasons and de-duplicated against your suppliers", "After you approve, one invitation with your registration link and an opt-out"]},
  {id: "partner-finder", name: "Distributors & partners", icon: Handshake,
    summary: "Looks for prospective distributors, partners and candidates in the regions you want to grow in.",
    does: ["Shortlists with sources and reasons", "Hand-off to Sales CRM as leads", "No messages sent automatically"]},
  {id: "promotion", name: "Promotion helper", icon: Megaphone,
    summary: "Suggests listing improvements and content so the storefront is easier to find.",
    does: ["Checks product pages for missing details", "Drafts category and product copy for approval", "Tracks which pages are indexed"]},
];

export function AgentsHub() {
  const [status, setStatus] = useState<Status | null>(null); const [error, setError] = useState("");
  useEffect(() => { void api.request<Status>("/competitor-watch/status").then(setStatus).catch(e => setError(e instanceof Error ? e.message : "Status unavailable.")); }, []);
  return <div className="agh">
    <div className="page-heading"><div><p className="eyebrow">ADMINISTRATION</p><h1>AI agents</h1><p className="muted">Automated helpers that work on a schedule and hand their results to people for approval. They never change master data, contact anyone or place orders on their own.</p></div></div>
    <section className="agh-connection" aria-label="AI connection">
      <Bot aria-hidden="true"/>
      {status ? status.ai_configured
        ? <div><strong>AI connected: {status.provider === "openai" ? "OpenAI" : status.provider === "gemini" ? "Google Gemini" : "Anthropic Claude"}</strong><span>Text model {status.model}{status.embeddings ? " · matching by meaning" : ""}{status.pictures ? ` · pictures with ${status.image_model}` : " · pictures off"}{status.scheduler_enabled ? " · scheduler on" : " · scheduler off"}</span></div>
        : <div><strong>AI not connected</strong><span>Add <code>OPENAI_API_KEY</code>, <code>ANTHROPIC_API_KEY</code> or <code>GEMINI_API_KEY</code> to the server <code>.env</code> and restart the API. Agents still run the parts that need no AI.</span></div>
        : <div><strong>Checking the AI connection…</strong>{error && <span role="alert">{error}</span>}</div>}
    </section>
    <div className="agh-grid">{AGENTS.map(a => { const Icon = a.icon; const live = !!a.href; return <article key={a.id} className={`agh-card${live ? "" : " is-planned"}`}>
      <header><span className="agh-icon"><Icon aria-hidden="true"/></span><div><h2>{a.name}</h2><span className={`agh-pill${live ? " is-live" : ""}`}>{live ? "Active" : "Planned"}</span></div></header>
      <p>{a.summary}</p>
      <ul>{a.does.map(d => <li key={d}>{d}</li>)}</ul>
      <footer>{live ? <Link className="button-primary" href={a.href!}>Open {a.name.toLowerCase()}<ArrowRight aria-hidden="true"/></Link> : <span className="muted">Not built yet. Ask to start it when you are ready.</span>}</footer>
    </article>; })}</div>
  </div>;
}
