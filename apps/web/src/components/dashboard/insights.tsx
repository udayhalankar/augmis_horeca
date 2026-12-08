"use client";
/* Overview dashboard: the charts each signed-in role is allowed to see (sales, service, purchasing, warehouse, supplier). */
import {useEffect, useState} from "react";
import Link from "next/link";
import {api} from "@/lib/api";
import {formatMoney} from "@/lib/format";
import {BarList, ChartCard, ColumnChart, compact, Legend, LineChart, SegmentBar, StatTile, seriesColor} from "@/components/charts/charts";

type Num = string | number;
type Insights = {
  sales?: {currency: string; own_only: boolean; weekly: {week: string; orders: number; value: Num}[]; this_month_value: Num; last_month_value: Num; open_by_status: Record<string, number>; by_channel: Record<string, number>};
  service?: {weekly: {week: string; opened: number; closed: number}[]; open: number; overdue: number; by_category: Record<string, number>};
  procurement?: {currency: string; monthly: {month: string; orders: number; value: Num}[]; top_suppliers: {name: string; value: Num}[]; po_by_status: Record<string, number>};
  warehouse?: {products_available: number; products_committed: number; products_empty: number; skus_by_warehouse: {name: string; skus: number}[]};
  supplier?: {supplier: string; open_rfqs: number; po_by_status: Record<string, number>; invoice_value_by_status: Record<string, Num>};
};

const n = (v: Num | undefined) => Number(v) || 0;
const human = (k: string) => k.replaceAll("_", " ").replace(/^./, c => c.toUpperCase());
const weekLabel = (iso: string) => new Date(iso).toLocaleDateString("en-IN", {day: "numeric", month: "short"});
const monthLabel = (iso: string) => new Date(iso).toLocaleDateString("en-IN", {month: "short"});
const money = (currency: string) => (v: number) => `₹${compact(v)}`.replace("₹", currency === "INR" ? "₹" : `${currency} `);
const sum = (o: Record<string, number>) => Object.values(o).reduce((a, b) => a + b, 0);
const ORDER_STATES: [string, string[], string][] = [["Awaiting confirmation", ["draft"], "var(--viz-2)"], ["Confirmed", ["confirmed", "credit_approved"], "var(--viz-1)"], ["In fulfilment", ["allocated", "picking", "packed", "dispatched"], "var(--viz-3)"]];

export function DashboardInsights() {
  const [data, setData] = useState<Insights | null>(null); const [error, setError] = useState("");
  useEffect(() => { let live = true; void api.request<Insights>("/insights/overview").then(r => { if (live) setData(r); }).catch(e => { if (live) setError(e instanceof Error ? e.message : "Insights are unavailable."); }); return () => { live = false; }; }, []);
  if (error) return <p className="error-box" role="alert">{error}</p>;
  if (!data) return <div className="viz-grid-layout" aria-busy="true"><div className="viz-card" style={{height: 280}}/><div className="viz-card" style={{height: 280}}/></div>;
  if (!Object.keys(data).length) return null;
  const s = data.sales, sv = data.service, p = data.procurement, w = data.warehouse, sup = data.supplier;
  const change = s && n(s.last_month_value) ? (n(s.this_month_value) - n(s.last_month_value)) / n(s.last_month_value) * 100 : null;
  const weeklyOrders = s ? s.weekly.reduce((a, r) => a + r.orders, 0) : 0;
  return <div className="viz-root dash-insights">
    <div className="viz-stats">
      {s && <StatTile label={s.own_only ? "Your sales this month" : "Sales this month"} value={formatMoney(s.this_month_value, s.currency)} delta={change === null ? null : {text: `${Math.abs(change).toFixed(0)}% vs last month`, good: change >= 0}} hint={`Last month ${formatMoney(s.last_month_value, s.currency)}`}/>}
      {s && <StatTile label="Orders · last 12 weeks" value={weeklyOrders.toLocaleString("en-IN")} hint={`${sum(s.open_by_status).toLocaleString("en-IN")} open orders`}/>}
      {sv && <StatTile label="Open service cases" value={sv.open.toLocaleString("en-IN")} hint={sv.overdue ? `${sv.overdue} past resolution due` : "None overdue"} tone={sv.overdue ? "bad" : undefined}/>}
      {w && <StatTile label="Products out of stock" value={w.products_empty.toLocaleString("en-IN")} hint={`${w.products_available.toLocaleString("en-IN")} available to sell`} tone={w.products_empty ? "warn" : undefined}/>}
      {p && <StatTile label="Purchase orders this month" value={formatMoney(p.monthly[p.monthly.length - 1]?.value || 0, p.currency)} hint={`${p.monthly[p.monthly.length - 1]?.orders || 0} POs raised`}/>}
      {sup && <StatTile label="Open RFQs for you" value={String(sup.open_rfqs)} hint={sup.supplier}/>}
      {sup && <StatTile label="Active purchase orders" value={String(sum(sup.po_by_status))}/>}
    </div>

    <div className="viz-grid-layout">
      {s && <ChartCard title="Sales value by week" subtitle={`${s.own_only ? "Your orders" : "All orders"} · last 12 weeks, excluding cancelled`}
        table={{headings: ["Week starting", "Orders", "Value"], rows: s.weekly.map(r => [weekLabel(r.week), r.orders, formatMoney(r.value, s.currency)])}} action={<Link className="viz-link" href="/sales">Open sales</Link>}>
        <LineChart label="Sales value by week" name="Order value" format={money(s.currency)} data={s.weekly.map(r => ({label: weekLabel(r.week), full: `Week of ${weekLabel(r.week)} · ${r.orders} orders`, value: n(r.value)}))}/>
      </ChartCard>}
      {s && <ChartCard title="Open orders by stage" subtitle="Where today's open orders are"
        table={{headings: ["Status", "Orders"], rows: Object.entries(s.open_by_status).map(([k, v]) => [human(k), v])}}>
        <SegmentBar parts={ORDER_STATES.map(([label, keys, color]) => ({label, color, value: keys.reduce((a, k) => a + (s.open_by_status[k] || 0), 0)}))} empty="No open orders."/>
      </ChartCard>}
      {sv && <ChartCard title="Service cases opened vs closed" subtitle="Per week · last 12 weeks"
        table={{headings: ["Week starting", "Opened", "Closed"], rows: sv.weekly.map(r => [weekLabel(r.week), r.opened, r.closed])}} action={<Link className="viz-link" href="/service">Open service</Link>}>
        <Legend series={[{name: "Opened", color: seriesColor(0)}, {name: "Closed", color: seriesColor(1)}]}/>
        <ColumnChart label="Service cases opened and closed per week" series={[{key: "o", name: "Opened"}, {key: "c", name: "Closed"}]} format={v => String(Math.round(v))} data={sv.weekly.map(r => ({label: weekLabel(r.week), full: `Week of ${weekLabel(r.week)}`, values: [r.opened, r.closed]}))}/>
      </ChartCard>}
      {sv && <ChartCard title="Open cases by category" subtitle="Cases not yet closed" table={{headings: ["Category", "Open cases"], rows: Object.entries(sv.by_category).map(([k, v]) => [human(k), v])}}>
        <BarList items={Object.entries(sv.by_category).map(([k, v]) => ({label: human(k), value: v}))} empty="No open cases."/>
      </ChartCard>}
      {p && <ChartCard title="Purchase order value by month" subtitle="Approved and issued POs · last 6 months"
        table={{headings: ["Month", "POs", "Value"], rows: p.monthly.map(r => [monthLabel(r.month), r.orders, formatMoney(r.value, p.currency)])}} action={<Link className="viz-link" href="/procurement">Open purchasing</Link>}>
        <ColumnChart label="Purchase order value by month" series={[{key: "v", name: "PO value"}]} format={money(p.currency)} data={p.monthly.map(r => ({label: monthLabel(r.month), full: `${monthLabel(r.month)} · ${r.orders} POs`, values: [n(r.value)]}))}/>
      </ChartCard>}
      {p && <ChartCard title="Top suppliers by PO value" subtitle="Last 6 months" table={{headings: ["Supplier", "PO value"], rows: p.top_suppliers.map(r => [r.name, formatMoney(r.value, p.currency)])}}>
        <BarList items={p.top_suppliers.map(r => ({label: r.name, value: n(r.value)}))} format={money(p.currency)} empty="No purchase orders yet."/>
      </ChartCard>}
      {w && <ChartCard half title="Stock health" subtitle="Products with stock records, by what can be sold now" action={<Link className="viz-link" href="/wms">Open warehouse</Link>}
        table={{headings: ["State", "Products"], rows: [["Available to sell", w.products_available], ["Fully reserved or on hold", w.products_committed], ["Out of stock", w.products_empty]]}}>
        <SegmentBar parts={[{label: "Available to sell", value: w.products_available, color: "var(--viz-good)"}, {label: "Fully reserved or on hold", value: w.products_committed, color: "var(--viz-warning)"}, {label: "Out of stock", value: w.products_empty, color: "var(--viz-critical)"}]} empty="No stock recorded yet."/>
      </ChartCard>}
      {w && <ChartCard half title="Products stocked per warehouse" subtitle="Distinct products with stock on hand" table={{headings: ["Warehouse", "Products"], rows: w.skus_by_warehouse.map(r => [r.name, r.skus])}}>
        <BarList items={w.skus_by_warehouse.map(r => ({label: r.name, value: r.skus}))} empty="No stock recorded yet."/>
      </ChartCard>}
      {sup && <ChartCard title="Your purchase orders by status" table={{headings: ["Status", "POs"], rows: Object.entries(sup.po_by_status).map(([k, v]) => [human(k), v])}} action={<Link className="viz-link" href="/supplier">Open portal</Link>}>
        <BarList items={Object.entries(sup.po_by_status).map(([k, v]) => ({label: human(k), value: v}))} empty="No purchase orders yet."/>
      </ChartCard>}
      {sup && <ChartCard title="Your invoices by status" subtitle="Invoice value" table={{headings: ["Status", "Value"], rows: Object.entries(sup.invoice_value_by_status).map(([k, v]) => [human(k), formatMoney(v)])}}>
        <BarList items={Object.entries(sup.invoice_value_by_status).map(([k, v]) => ({label: human(k), value: n(v)}))} format={money("INR")} empty="No invoices yet."/>
      </ChartCard>}
    </div>
  </div>;
}
