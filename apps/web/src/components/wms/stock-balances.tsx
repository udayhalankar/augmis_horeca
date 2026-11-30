"use client";
import {Fragment, useMemo, useState} from "react";
import {AlertTriangle, ChevronRight, Package, Warehouse} from "lucide-react";
import type {WmsBalance} from "@nexahoreca/api-client";
import {formatNumber} from "@/lib/format";
import "./stock-balances.css";

const COLUMNS = [["on_hand", "On hand"], ["reserved", "Reserved"], ["available", "Available"], ["hold_damage", "Hold / damage"],
  ["receiving", "Receiving"], ["picked", "Picked"], ["in_transit", "In transit"]] as const;
type Key = typeof COLUMNS[number][0];
const num = (v: unknown) => Number(v) || 0;
const show = (v: number) => v ? formatNumber(v) : "—";

/** Stock balances grouped by product: one card per product, one row per warehouse, bins on demand. */
export function StockBalances({balances}: {balances: WmsBalance[]}) {
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const products = useMemo(() => {
    const map = new Map<string, {code: string; name: string; uom: string; rows: WmsBalance[]}>();
    for (const b of balances) { const g = map.get(b.product_id) || {code: b.product_code, name: b.product_name, uom: b.uom_code, rows: []}; g.rows.push(b); map.set(b.product_id, g); }
    return [...map.entries()].map(([id, g]) => {
      const total = Object.fromEntries(COLUMNS.map(([k]) => [k, g.rows.reduce((s, r) => s + num(r[k]), 0)])) as Record<Key, number>;
      return {id, ...g, rows: [...g.rows].sort((a, b) => num(b.on_hand) - num(a.on_hand)), total};
    }).sort((a, b) => a.code.localeCompare(b.code));
  }, [balances]);

  if (!balances.length) return <p className="sb-empty"><Package aria-hidden="true"/>No stock records yet. Receive goods or request an independently approved opening-stock adjustment.</p>;

  return <div className="sb">{products.map(p => {
    const ratio = p.total.on_hand ? Math.min(100, p.total.available / p.total.on_hand * 100) : 0;
    return <article key={p.id} className="sb-card">
      <header>
        <span className="sb-icon"><Package aria-hidden="true"/></span>
        <div className="sb-title"><span className="sb-code">{p.code}</span><h3>{p.name}</h3><small>{p.rows.length} warehouse{p.rows.length === 1 ? "" : "s"} · {p.uom}</small></div>
        <dl className="sb-kpis">
          <div><dt>On hand</dt><dd>{formatNumber(p.total.on_hand)}</dd></div>
          <div className="is-available"><dt>Available</dt><dd>{formatNumber(p.total.available)}</dd></div>
          <div><dt>Reserved</dt><dd>{formatNumber(p.total.reserved)}</dd></div>
          {p.total.hold_damage > 0 && <div className="is-hold"><dt>On hold</dt><dd>{formatNumber(p.total.hold_damage)}</dd></div>}
        </dl>
      </header>
      <div className="sb-bar" title={`${Math.round(ratio)}% of on-hand stock is available`}><span style={{width: `${ratio}%`}}/></div>
      <div className="table-scroll"><table className="sb-table">
        <thead><tr><th>Warehouse</th>{COLUMNS.map(([k, label]) => <th key={k} className="is-num">{label}</th>)}<th aria-label="Bins"/></tr></thead>
        <tbody>{p.rows.map(r => {
          const id = `${p.id}:${r.warehouse_id}`, expanded = !!open[id], bins = r.bins || [];
          return <Fragment key={id}>
            <tr className={expanded ? "is-open" : ""}>
              <td><span className="sb-wh"><Warehouse aria-hidden="true"/>{r.warehouse_name}</span></td>
              {COLUMNS.map(([k]) => <td key={k} className={`is-num col-${k}${num(r[k]) ? "" : " is-zero"}`}>{show(num(r[k]))}{k === "hold_damage" && num(r[k]) > 0 && <AlertTriangle className="sb-warn" aria-label="Stock on hold"/>}</td>)}
              <td className="sb-bins-cell">{bins.length > 0 && <button type="button" aria-expanded={expanded} onClick={() => setOpen(o => ({...o, [id]: !expanded}))}><ChevronRight aria-hidden="true"/>{bins.length} bin{bins.length === 1 ? "" : "s"}</button>}</td>
            </tr>
            {expanded && <tr className="sb-bin-row"><td colSpan={COLUMNS.length + 2}>
              <ul className="sb-bins">{bins.map((bin, i) => <li key={i}><strong>{bin.bin_code}</strong><span className={`sb-bucket bucket-${String(bin.bucket).replace(/[^a-z_]/g, "")}`}>{String(bin.bucket).replaceAll("_", " ")}</span><span>Qty <b>{formatNumber(bin.quantity)}</b></span>{num(bin.reserved) > 0 && <span>Reserved <b>{formatNumber(bin.reserved)}</b></span>}</li>)}</ul>
            </td></tr>}
          </Fragment>;
        })}</tbody>
        {p.rows.length > 1 && <tfoot><tr><th>Total</th>{COLUMNS.map(([k]) => <td key={k} className={`is-num col-${k}${p.total[k] ? "" : " is-zero"}`}>{show(p.total[k])}</td>)}<td/></tr></tfoot>}
      </table></div>
    </article>;
  })}</div>;
}
