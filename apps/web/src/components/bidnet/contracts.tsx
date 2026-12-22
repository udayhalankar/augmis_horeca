"use client";
/* PO / contract draft prepared from an awarded auction: header, commercial terms, line items, documents. Preview. */
import Link from "next/link";
import {useState} from "react";
import {FileSignature, FileText, ListOrdered, Paperclip, ReceiptText} from "lucide-react";
import {Button} from "@/components/ui/form";
import {StatusBadge} from "@/components/ui/display";
import {BidnetPage} from "./shell";
import {BIDS, inr} from "./demo";

const CONTRACTS = [
  {code: "CT-2026-0008", po: "PO-2026-0051", supplier: BIDS[0].supplier, auction: "RA-2026-0008", value: BIDS[0].total, status: "draft", label: "Draft"},
  {code: "CT-2026-0007", po: "PO-2026-0042", supplier: "Prime Kitchen Systems", auction: "RA-2026-0006", value: 1068000, status: "pending_approval", label: "Finance approval"},
  {code: "CT-2026-0005", po: "PO-2026-0033", supplier: "Coastal Guest Care", auction: "RA-2026-0004", value: 286500, status: "accepted", label: "Accepted by supplier"},
];

export function BidnetContracts() {
  const award = BIDS[0];
  const [head, setHead] = useState({po: "PO-2026-0051", effective: "2027-01-02", currency: "INR", deliverTo: "Central warehouse, Bhiwandi", payment: award.payment, delivery: `Delivered within ${award.leadDays} days of PO, freight included`, warranty: award.warranty, gst: 18});
  const [lines, setLines] = useState(award.lines.map(l => ({...l})));
  const [docs, setDocs] = useState<string[]>(["Award recommendation RA-2026-0008.pdf", "Specification sheet · amenity kits.pdf"]);
  const [note, setNote] = useState("");
  const subtotal = lines.reduce((s, l) => s + l.qty * l.unit, 0);
  const gst = subtotal * head.gst / 100;
  const set = (k: keyof typeof head) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setHead({...head, [k]: k === "gst" ? Number(e.target.value) : e.target.value});
  const changed = Math.abs(subtotal - award.total) > 0.5;

  return <BidnetPage title="PO / contract draft" intro={`From the award of RA-2026-0008 to ${award.supplier}. Prices start from the winning bid; any change from it needs a reason and is flagged to approvers.`}>
    <section className="bn-card" aria-labelledby="bn-list"><h2 id="bn-list"><FileSignature aria-hidden="true"/>Contracts and POs from auctions</h2>
      <div className="bn-scroll"><table className="bn-table"><thead><tr><th>Contract</th><th>PO</th><th>Supplier</th><th>Auction</th><th className="num">Value</th><th>Status</th></tr></thead>
        <tbody>{CONTRACTS.map(c => <tr key={c.code}><td>{c.code}</td><td>{c.po}</td><td>{c.supplier}</td><td>{c.auction}</td><td className="num">{inr(c.value)}</td>
          <td>{c.status === "pending_approval" ? <Link href="/bidnet/contracts/approval"><StatusBadge status={c.status}>{c.label}</StatusBadge></Link> : <StatusBadge status={c.status}>{c.label}</StatusBadge>}</td></tr>)}</tbody></table></div>
    </section>
    <div className="bn-grid-2">
      <section className="bn-card" aria-labelledby="bn-h"><h2 id="bn-h"><FileText aria-hidden="true"/>Header · CT-2026-0008</h2>
        <div className="bn-form"><label>PO number<input value={head.po} onChange={set("po")}/></label><label>Supplier<input value={award.supplier} readOnly/></label>
          <label>Auction reference<input value="RA-2026-0008" readOnly/></label><label>Currency<select value={head.currency} onChange={set("currency")}><option>INR</option></select></label>
          <label>Effective date<input type="date" value={head.effective} onChange={set("effective")}/></label><label>Deliver to<input value={head.deliverTo} onChange={set("deliverTo")}/></label></div>
      </section>
      <section className="bn-card" aria-labelledby="bn-t"><h2 id="bn-t"><ReceiptText aria-hidden="true"/>Commercial terms</h2>
        <div className="bn-form"><label>Award amount<input value={inr(award.total)} readOnly/></label><label>Payment terms<input value={head.payment} onChange={set("payment")}/></label>
          <label>GST rate<select value={head.gst} onChange={set("gst")}>{[0, 5, 12, 18, 28].map(r => <option key={r} value={r}>{r}%</option>)}</select></label>
          <label className="is-wide">Delivery terms<input value={head.delivery} onChange={set("delivery")}/></label><label className="is-wide">Warranty<input value={head.warranty} onChange={set("warranty")}/></label></div>
      </section>
    </div>
    <section className="bn-card" aria-labelledby="bn-l"><h2 id="bn-l"><ListOrdered aria-hidden="true"/>Line items</h2>
      <div className="bn-scroll"><table className="bn-table"><thead><tr><th>Item / description</th><th className="num">Quantity</th><th>UOM</th><th className="num">Unit price (₹)</th><th className="num">Line total</th></tr></thead>
        <tbody>{lines.map((l, i) => <tr key={l.item}><td>{l.item}</td>
          <td className="num"><input type="number" min={0} aria-label={`Quantity of ${l.item}`} value={l.qty} onChange={e => setLines(lines.map((x, j) => j === i ? {...x, qty: Number(e.target.value)} : x))}/></td><td>{l.uom}</td>
          <td className="num"><input type="number" min={0} step="0.01" aria-label={`Unit price of ${l.item}`} value={l.unit} onChange={e => setLines(lines.map((x, j) => j === i ? {...x, unit: Number(e.target.value)} : x))}/></td>
          <td className="num">{inr(l.qty * l.unit)}</td></tr>)}</tbody>
        <tfoot><tr><td colSpan={4}>Subtotal</td><td className="num">{inr(subtotal)}</td></tr><tr><td colSpan={4}>GST {head.gst}%</td><td className="num">{inr(gst)}</td></tr>
          <tr><td colSpan={4}>PO total</td><td className="num">{inr(subtotal + gst)}</td></tr></tfoot></table></div>
      {changed && <p className="bn-sla is-soon">The subtotal differs from the winning bid ({inr(award.total)}) by {inr(subtotal - award.total)}. Approvers will see this change and its reason.</p>}
    </section>
    <section className="bn-card" aria-labelledby="bn-docs"><h2 id="bn-docs"><Paperclip aria-hidden="true"/>Documents</h2>
      <ul className="bn-list">{docs.map(d => <li key={d}><span>{d}</span><button type="button" className="button-text" onClick={() => setDocs(docs.filter(x => x !== d))}>Remove</button></li>)}</ul>
      <label className="bn-muted">Attach draft contract or supporting documents <input type="file" multiple onChange={e => setDocs([...docs, ...Array.from(e.target.files ?? []).map(f => f.name)])}/></label>
      <div className="bn-actions"><Button variant="secondary" onClick={() => setNote("Preview: the draft would be saved as version 1.")}>Save draft</Button>
        <Button onClick={() => setNote("Preview: CT-2026-0008 would go to Procurement review, then Manager, then Legal and Finance in parallel.")}>Submit for approval</Button>
        <Link className="button-text" href="/bidnet/contracts/approval">See the approval workflow →</Link></div>
      {note && <p className="bn-note" role="status">{note}</p>}
    </section>
  </BidnetPage>;
}
