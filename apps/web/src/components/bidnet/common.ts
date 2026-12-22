"use client";
/* Shared helpers for the BIDNET screens: money, deadlines and loading data from the server. */
import {useCallback, useEffect, useState} from "react";
import {api} from "@/lib/api";

export const num = (value: unknown) => Number(value ?? 0) || 0;
export const inr = (value: unknown) => new Intl.NumberFormat("en-IN", {style: "currency", currency: "INR", maximumFractionDigits: 0}).format(num(value));
export const inr2 = (value: unknown) => new Intl.NumberFormat("en-IN", {style: "currency", currency: "INR", minimumFractionDigits: 2, maximumFractionDigits: 2}).format(num(value));
export const pct = (value: number) => `${value.toFixed(1)}%`;
export const newCommand = () => (typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`);

/** A reply deadline as text and tone: overdue, due within 24 hours, or later. */
export function deadline(iso: string | null | undefined, now = Date.now()): {text: string; tone: "ok" | "soon" | "overdue"} {
  if (!iso) return {text: "No deadline", tone: "ok"};
  const ms = new Date(iso).getTime() - now;
  const hours = Math.round(Math.abs(ms) / 3600000);
  const span = hours >= 48 ? `${Math.round(hours / 24)} days` : `${hours} h`;
  if (ms < 0) return {text: `Overdue by ${span}`, tone: "overdue"};
  return {text: `Due in ${span}`, tone: hours < 24 ? "soon" : "ok"};
}

/** Load a server resource; reload() fetches it again. */
export function useLoad<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!path) return;
    let live = true;
    api.request<T>(path).then(r => { if (live) { setData(r); setError(null); } }).catch(e => { if (live) setError(e); });
    return () => { live = false; };
  }, [path, tick]);
  const reload = useCallback(() => setTick(t => t + 1), []);
  return {data, setData, error, setError, reload};
}

export type Overview = {
  auctions: {id: string; code: string; title: string; status: string; starting_price: string; best: string | null; bids: number; suppliers: number; owner: string; opens_at: string | null; closes_at: string | null}[];
  alerts: {tone: "danger" | "warning" | "info"; text: string; href: string}[];
  contracts: Record<"draft" | "pending_approval" | "sent" | "accepted", number>;
  open_cases: number;
};

export type Line = {source_line_id: string; product_id?: string; product_code: string; item: string; description: string; quantity: string; uom: string; unit_price: string; tax_rate: string; net_amount?: string; tax_amount?: string};
export type Terms = {currency: string; effective_on: string; deliver_to: string; delivery_on?: string; delivery: string; payment: string; warranty: string; freight: string; other_charges: string; charges_tax_rate: string};
export type Version = {number: number; label: string; terms: Terms; lines: Line[]; documents: {id: string; filename: string; size: number; uploaded_at: string}[];
  subtotal: string; tax: string; total: string; change_reason: string; created_by: string; created_at: string};
export type Step = {id: string; number: number; position: number; stage: number; name: string; lane: string; kind: "review" | "approval"; state: string; decided_by: string | null; decided_at: string | null; comment: string};
export type ContractSummary = {id: string; code: string; status: string; auction_id: string; auction_code: string; auction_title: string; supplier_id: string; supplier: string;
  purchase_order_code: string | null; subtotal: string; total: string; current: number; respond_by: string | null; version: number; created_at: string};
export type Contract = ContractSummary & {chain_name: string; response: {decision?: string; comments?: string; history?: {at: string; text: string}[]}; signed_copy: {filename: string; size: number} | null;
  award_amount: string; created_by: string; versions: Version[]; steps: Step[]; my_step: Step | null; why_not: string; cases: {id: string; code: string; subject: string; status: string}[];
  can_edit: boolean; can_send: boolean};

export const CONTRACT_STATUS: Record<string, string> = {draft: "Draft", pending_approval: "In approval", changes_requested: "Changes requested", rejected: "Rejected",
  approved: "Approved", sent: "Sent to supplier", accepted: "Accepted by supplier", declined: "Rejected by supplier"};
export const AUCTION_STATUS: Record<string, string> = {draft: "Draft", pending_approval: "Pending approval", approved: "Approved", scheduled: "Scheduled", live: "Live",
  closed: "Closed", evaluation: "Evaluation", awarded: "Awarded", cancelled: "Cancelled", rejected: "Rejected"};

/** Recalculate a contract's totals the same way the server does: line net + tax, plus freight and other charges with their tax. */
export function contractTotals(lines: Line[], terms: Terms) {
  let net = 0, tax = 0;
  for (const l of lines) { const amount = Math.round(num(l.quantity) * num(l.unit_price) * 100) / 100; net += amount; tax += Math.round(amount * num(l.tax_rate)) / 100; }
  const charges = num(terms.freight) + num(terms.other_charges);
  const chargesTax = Math.round(charges * num(terms.charges_tax_rate)) / 100;
  return {subtotal: net + charges, tax: tax + chargesTax, total: net + charges + tax + chargesTax};
}
