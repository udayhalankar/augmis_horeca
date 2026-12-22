"use client";
/* Supplier side of BIDNET: the supplier's dashboard and accepting or rejecting a PO. Preview. */
import Link from "next/link";
import {useState} from "react";
import {BellRing, CheckCircle2, ClipboardCheck, FileDown, Gavel, History, Mail, Trophy, Upload} from "lucide-react";
import {Button} from "@/components/ui/form";
import {StatusBadge} from "@/components/ui/display";
import {BidnetPage} from "./shell";
import {inr} from "./demo";

export function BidnetSupplierHome() {
  return <BidnetPage side="supplier" title="Supplier dashboard" intro="What a supplier sees after signing in: invitations to respond to, auctions to bid in, results, and tasks. Shown here as Sunrise Hospitality Supplies.">
    <div className="bn-grid">
      <section className="bn-card" aria-labelledby="sd-i"><h2 id="sd-i"><Mail aria-hidden="true"/>Invitations</h2>
        <ul className="bn-list"><li><span><strong>Banquet chafing dishes & buffet ware</strong><small>RA-2026-0010 · confirm participation by 26 Dec</small></span><Link href="/supplier/auctions">Review</Link></li>
          <li><span><strong>Housekeeping chemicals · annual</strong><small>RA-2026-0011 · qualification documents pending</small></span><StatusBadge status="pending">Qualification</StatusBadge></li></ul></section>
      <section className="bn-card" aria-labelledby="sd-l"><h2 id="sd-l"><Gavel aria-hidden="true"/>Live and upcoming auctions</h2>
        <ul className="bn-list"><li><span><strong>RA-2026-0010 · live</strong><small>Your rank 2 · best price {inr(361500)} · ends in 00:44:12</small></span><Link className="button-primary" href="/supplier/auctions">Bid now</Link></li>
          <li><span><strong>RA-2026-0012 · upcoming</strong><small>Opens 30 Dec, 15:00</small></span><StatusBadge status="scheduled"/></li></ul></section>
      <section className="bn-card" aria-labelledby="sd-r"><h2 id="sd-r"><Trophy aria-hidden="true"/>Results</h2>
        <ul className="bn-list"><li><span><strong>Room amenities kits</strong><small>RA-2026-0008 · PO-2026-0051 waiting for your answer</small></span><Link href="/bidnet/supplier/po"><StatusBadge status="won">Won</StatusBadge></Link></li>
          <li><span><strong>Disposable containers · Q4</strong><small>RA-2026-0003</small></span><StatusBadge status="lost" tone="neutral">Not selected</StatusBadge></li>
          <li><span><strong>Commercial dishwasher</strong><small>RA-2026-0006</small></span><StatusBadge status="pending">Award pending</StatusBadge></li></ul></section>
      <section className="bn-card" aria-labelledby="sd-t"><h2 id="sd-t"><BellRing aria-hidden="true"/>Tasks & alerts</h2>
        <ul className="bn-list"><li><span>Upload a valid BIS certificate (expires 31 Dec)</span><StatusBadge status="due_soon" tone="warning">Due soon</StatusBadge></li>
          <li><span>Answer the buyer’s question on RA-2026-0010 lot 2</span><Link href="/bidnet/disputes">Open</Link></li>
          <li><span>Accept or reject PO-2026-0051</span><Link href="/bidnet/supplier/po">Respond</Link></li></ul></section>
    </div>
  </BidnetPage>;
}

const PO_LINES = [{item: "Amenity kit · standard room", qty: 9000, uom: "kit", unit: 58}, {item: "Amenity kit · suite", qty: 1200, uom: "kit", unit: 142}, {item: "Dental & shaving kit", qty: 6000, uom: "kit", unit: 18.4}];

export function BidnetSupplierPo() {
  const [answer, setAnswer] = useState<"accept" | "reject" | "">("");
  const [comments, setComments] = useState("");
  const [signed, setSigned] = useState("");
  const [history, setHistory] = useState([{at: "22 Dec, 09:00", text: "PO-2026-0051 sent by NexaHORECA India Demo"}, {at: "22 Dec, 09:30", text: "Opened by Sunrise Hospitality Supplies"}]);
  const subtotal = PO_LINES.reduce((s, l) => s + l.qty * l.unit, 0);
  const done = history.some(h => h.text.startsWith("Accepted") || h.text.startsWith("Rejected"));
  const ready = answer === "accept" ? !!signed : answer === "reject" ? comments.trim().length >= 10 : false;
  return <BidnetPage side="supplier" title="Supplier acceptance" intro="The winning supplier accepts or rejects the purchase order. Accepting needs the signed copy; rejecting needs a reason.">
    <div className="bn-grid-2">
      <section className="bn-card" aria-labelledby="sa-po"><h2 id="sa-po"><ClipboardCheck aria-hidden="true"/>Purchase order PO-2026-0051</h2>
        <ul className="bn-list"><li><span>Buyer</span><strong>NexaHORECA India Demo</strong></li><li><span>From auction</span><strong>RA-2026-0008 · Room amenities kits</strong></li>
          <li><span>Deliver to</span><strong>Central warehouse, Bhiwandi · within 12 days</strong></li><li><span>Payment terms</span><strong>45 days</strong></li>
          <li><span>Total excl. GST</span><strong>{inr(subtotal)}</strong></li><li><span>GST 18%</span><strong>{inr(subtotal * 0.18)}</strong></li>
          <li><span>Respond by</span><strong className="bn-sla is-soon">24 Dec, 18:00</strong></li></ul>
        <div className="bn-scroll"><table className="bn-table"><thead><tr><th>Item</th><th className="num">Qty</th><th className="num">Unit</th><th className="num">Total</th></tr></thead>
          <tbody>{PO_LINES.map(l => <tr key={l.item}><td>{l.item}</td><td className="num">{l.qty.toLocaleString("en-IN")} {l.uom}</td><td className="num">₹{l.unit.toFixed(2)}</td><td className="num">{inr(l.qty * l.unit)}</td></tr>)}</tbody></table></div>
        <div className="bn-actions"><Button variant="secondary" icon={FileDown} disabled title="Available once the backend is connected">Download PO copy</Button></div>
      </section>
      <section className="bn-card" aria-labelledby="sa-r"><h2 id="sa-r"><CheckCircle2 aria-hidden="true"/>Your response</h2>
        {done ? <p className="bn-note" role="status">Response sent. The buyer has been told.</p> : <>
          <div className="bn-actions" role="radiogroup" aria-label="Accept or reject">
            <label><input type="radio" name="po-answer" checked={answer === "accept"} onChange={() => setAnswer("accept")}/> Accept PO</label>
            <label><input type="radio" name="po-answer" checked={answer === "reject"} onChange={() => setAnswer("reject")}/> Reject PO</label></div>
          <label className="bn-muted">Comments / exceptions{answer === "reject" ? " (required)" : ""}<textarea value={comments} onChange={e => setComments(e.target.value)} placeholder="e.g. delivery of suite kits in two lots"/></label>
          {answer === "accept" && <label className="bn-muted"><Upload aria-hidden="true" style={{width: 14}}/> Upload signed PO<input type="file" accept=".pdf,.jpg,.png" onChange={e => setSigned(e.target.files?.[0]?.name ?? "")}/></label>}
          {signed && <p className="bn-muted">Attached: {signed}</p>}
          <div className="bn-actions"><Button disabled={!ready} onClick={() => setHistory([...history, {at: "Now", text: answer === "accept" ? `Accepted${comments ? ` with comments: “${comments}”` : ""}${signed ? `; signed copy ${signed}` : ""}` : `Rejected: “${comments}”`}])}>Confirm response</Button></div></>}
        <h3 className="bn-muted" style={{display: "flex", gap: 6, alignItems: "center"}}><History aria-hidden="true" style={{width: 16}}/>Response history</h3>
        <ul className="bn-list">{history.map((h, i) => <li key={i}><span>{h.text}</span><small>{h.at}</small></li>)}</ul>
      </section>
    </div>
  </BidnetPage>;
}
