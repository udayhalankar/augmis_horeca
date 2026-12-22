"use client";
/* Printable contract / PO: parties with tax IDs, items (awarded and extra), totals, terms, approvals and the
   supplier's e-signature evidence. Use the browser's Print (or Save as PDF). */
import Link from "next/link";
import {Printer} from "lucide-react";
import {Button} from "@/components/ui/form";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {formatDateTime} from "@/lib/format";
import {CONTRACT_STATUS, DOC_TYPES, inr2, num, useLoad, type Contract, type Party} from "./common";
import "./bidnet.css";

function PartyBlock({title, p}: {title: string; p?: Party}) {
  return <div><h3>{title}</h3>{p ? <p><strong>{p.name}</strong><br/>{p.address || "—"}<br/>GSTIN: {p.gstin || "—"} · PAN: {p.pan || "—"}{p.email ? <><br/>{p.email}{p.phone ? ` · ${p.phone}` : ""}</> : null}</p> : <p>—</p>}</div>;
}

export function BidnetContractPrint({contractId}: {contractId?: string}) {
  const {data, error} = useLoad<Contract>(contractId ? `/bidnet/contracts/${contractId}` : null);
  if (!contractId) return <p><Link href="/bidnet/contracts">Open a contract first →</Link></p>;
  if (!data) return <ErrorMessage error={error}/>;
  const v = data.versions.find(x => x.number === data.current) ?? data.versions[data.versions.length - 1];
  const t = v.terms;
  const steps = data.steps.filter(s => s.number === data.current && s.state === "approved");
  const sig = data.response.signature;
  const discount = num(t.discount);
  return <article className="bn bn-print">
    <div className="bn-actions no-print"><Button icon={Printer} onClick={() => window.print()}>Print / save as PDF</Button><Link href={`/bidnet/contracts?id=${data.id}`}>← Back to the contract</Link></div>
    <header><h1>{DOC_TYPES[t.doc_type ?? "contract"] ?? "Contract"} {data.code}</h1>
      <p>Version {v.number} · {CONTRACT_STATUS[data.status]}{data.purchase_order_code ? ` · PO ${data.purchase_order_code}` : ""} · from auction {data.auction_code} ({data.auction_title}) · effective {t.effective_on || "—"}</p></header>
    <section className="bn-grid-2"><PartyBlock title="Buyer" p={t.parties?.buyer}/><PartyBlock title="Supplier" p={t.parties?.supplier}/></section>
    <table className="bn-table"><thead><tr><th>#</th><th>Item</th><th className="num">Qty</th><th>UOM</th><th className="num">Unit price</th><th className="num">GST</th><th className="num">Amount</th></tr></thead>
      <tbody>{v.lines.map((l, i) => <tr key={l.source_line_id ?? l.line_id}><td>{i + 1}</td><td>{l.item}{l.product_code ? ` (${l.product_code})` : ""}{l.extra ? " · additional item" : ""}{l.description ? <><br/><small>{l.description}</small></> : null}</td>
        <td className="num">{num(l.quantity).toLocaleString("en-IN")}</td><td>{l.uom}</td><td className="num">{inr2(l.unit_price)}</td><td className="num">{num(l.tax_rate)}%</td><td className="num">{inr2(l.gross_amount ?? l.net_amount)}</td></tr>)}</tbody>
      <tfoot>{discount > 0 && <tr><td colSpan={6}>Discount</td><td className="num">−{inr2(discount)}</td></tr>}
        {num(t.freight) + num(t.other_charges) > 0 && <tr><td colSpan={6}>Freight and other charges</td><td className="num">{inr2(num(t.freight) + num(t.other_charges))}</td></tr>}
        <tr><td colSpan={6}>Total excl. GST</td><td className="num">{inr2(v.subtotal)}</td></tr><tr><td colSpan={6}>GST</td><td className="num">{inr2(v.tax)}</td></tr>
        <tr><th colSpan={6}>Total ({t.currency})</th><th className="num">{inr2(v.total)}</th></tr></tfoot></table>
    <section><h3>Commercial terms</h3><ul>
      <li>Deliver to: {t.deliver_to}</li><li>Delivery: {t.delivery}{t.delivery_terms ? ` · ${t.delivery_terms}` : ""}</li><li>Payment: {t.payment}</li>{t.warranty && <li>Warranty: {t.warranty}</li>}</ul></section>
    {t.scope && <section><h3>Scope of supply</h3><p style={{whiteSpace: "pre-wrap"}}>{t.scope}</p></section>}
    {t.conditions && <section><h3>Terms and conditions</h3><p style={{whiteSpace: "pre-wrap"}}>{t.conditions}</p></section>}
    <section className="bn-grid-2">
      <div className="bn-sign"><h3>For the buyer</h3>{steps.length ? <ul>{steps.map(s => <li key={s.id}>{s.name}: {s.decided_by} · {formatDateTime(s.decided_at)}</li>)}</ul> : <p>Not yet approved.</p>}
        <p className="bn-sign-line">Authorised signatory</p></div>
      <div className="bn-sign"><h3>For the supplier</h3>{sig ? <p>Electronically signed by <strong>{sig.name}</strong>, {sig.title}<br/>{formatDateTime(sig.at)} · one-time code sent to {sig.email}<br/>
        Network address {sig.ip || "—"} · version {sig.version_number}<br/><small style={{wordBreak: "break-all"}}>Document fingerprint (SHA-256) {sig.document_sha256}</small></p>
        : <p className="bn-sign-line">Authorised signatory, name and designation</p>}</div></section>
  </article>;
}
