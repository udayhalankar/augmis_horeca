"use client";
/* Purchase facts for a product: preferred supplier, where it was last ordered from and recent purchase orders.
   Shown only to staff who can see company procurement (srm.internal); everyone else sees nothing. */
import {useEffect, useState} from "react";
import {History} from "lucide-react";
import {hasPermission} from "@nexahoreca/shared";
import {api} from "@/lib/api";
import {useSession} from "@/components/session-provider";
import "./purchase-info.css";

type Supplier = {id: string; code: string; name: string} | null;
type Order = {po_id: string; po_code: string; ordered_at: string; status: string; supplier: Supplier; product_code: string; variant: string;
  quantity: string; uom: string; unit_price: string; currency: string};
type Info = {preferred_suppliers: NonNullable<Supplier>[]; last_order: Order | null; recent_orders: Order[];
  suppliers_used: {supplier: Supplier; orders: number; last_ordered_at: string}[]};

const day = (v: string) => new Date(v).toLocaleDateString("en-IN", {day: "numeric", month: "short", year: "numeric"});
const money = (v: string, c: string) => `${c === "INR" ? "₹" : c + " "}${Number(v).toLocaleString("en-IN", {maximumFractionDigits: 2})}`;
const qty = (v: string) => Number(v).toLocaleString("en-IN", {maximumFractionDigits: 3});
const STATUS: Record<string, string> = {approved: "Approved", acknowledged: "Acknowledged", in_transit: "In transit", part_received: "Part received", received: "Received", closed: "Closed"};

/** productIds: one product, or every variant of a configurable product. compact: a one-line summary for order screens. */
export function PurchaseInfo({productIds, compact = false}: {productIds: string[]; compact?: boolean}) {
  const {user} = useSession();
  const allowed = !!user && hasPermission(user.permissions, "srm.internal");
  const key = productIds.filter(Boolean).join(",");
  const [info, setInfo] = useState<{key: string; data: Info} | null>(null);
  const [failed, setFailed] = useState<string | null>(null);

  useEffect(() => {
    if (!allowed || !key) return;
    let live = true;
    api.request<Info>(`/procurement/product-purchases?product_ids=${encodeURIComponent(key)}`)
      .then((data) => { if (live) { setInfo({key, data}); setFailed(null); } })
      .catch((e: Error) => { if (live) setFailed(e.message); });
    return () => { live = false; };
  }, [allowed, key]);

  if (!allowed || !key) return null;
  const data = info?.key === key ? info.data : null;
  const preferred = data?.preferred_suppliers.map((s) => s.name).join(", ") || "Not set";
  const last = data?.last_order;

  if (compact) return <p className="pi-compact" aria-label="Purchase history">
    {!data ? (failed ? "Purchase history unavailable." : "Loading purchase history…") : <>
      <span><b>Preferred:</b> {preferred}</span>
      <span><b>Last ordered:</b> {last ? `${last.supplier?.name ?? "Unknown supplier"} · ${day(last.ordered_at)} · ${qty(last.quantity)} ${last.uom} @ ${money(last.unit_price, last.currency)}` : "Never"}</span>
    </>}</p>;

  return <section className="pe-card pi-card" aria-labelledby="pi-title">
    <h2 id="pi-title"><History aria-hidden="true"/>Purchasing</h2>
    {!data ? <p className="pi-muted" role="status">{failed ?? "Loading…"}</p> : <>
      <dl className="pi-facts">
        <div><dt>Preferred supplier</dt><dd>{preferred}</dd></div>
        <div><dt>Last ordered from</dt><dd>{last ? <>{last.supplier?.name ?? "Unknown supplier"}<small>{day(last.ordered_at)} · {last.po_code}</small></> : "Never ordered"}</dd></div>
        {last && <div><dt>Last order</dt><dd>{qty(last.quantity)} {last.uom} @ {money(last.unit_price, last.currency)}<small>{last.variant || last.product_code} · {STATUS[last.status] ?? last.status}</small></dd></div>}
      </dl>
      {data.recent_orders.length > 1 && <details className="pi-recent"><summary>Recent orders ({data.recent_orders.length})</summary>
        <table><thead><tr><th>PO</th><th>Date</th><th>Supplier</th><th className="pi-num">Qty</th><th className="pi-num">Rate</th></tr></thead>
          <tbody>{data.recent_orders.map((o) => <tr key={o.po_id + o.product_code}><td>{o.po_code}{o.variant && <small>{o.variant}</small>}</td>
            <td>{day(o.ordered_at)}</td><td>{o.supplier?.name ?? "—"}</td><td className="pi-num">{qty(o.quantity)} {o.uom}</td><td className="pi-num">{money(o.unit_price, o.currency)}</td></tr>)}</tbody></table>
      </details>}
      {data.suppliers_used.length > 1 && <p className="pi-muted">Bought from {data.suppliers_used.length} suppliers: {data.suppliers_used.map((s) => `${s.supplier?.name ?? "?"} (${s.orders})`).join(", ")}</p>}
    </>}
  </section>;
}
