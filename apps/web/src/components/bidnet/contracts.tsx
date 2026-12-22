"use client";
/* PO / contract drafted from an approved award: header, commercial terms, line items, documents, submit, send. */
import Link from "next/link";
import {useState} from "react";
import {FilePlus2, FileSignature, FileText, ListOrdered, Paperclip, ReceiptText, Send} from "lucide-react";
import {Button} from "@/components/ui/form";
import {StatusBadge} from "@/components/ui/display";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {api} from "@/lib/api";
import {formatDateTime} from "@/lib/format";
import {BidnetPage} from "./shell";
import {CONTRACT_STATUS, contractTotals, inr, inr2, num, useLoad, type Contract, type ContractSummary, type Line, type Terms} from "./common";

type Listing = {items: ContractSummary[]; awards_ready: {award_id: string; auction_code: string; auction_title: string; supplier: string}[]};

export function BidnetContracts({contractId}: {contractId?: string}) {
  const [selected, setSelected] = useState(contractId);
  const {data, error, setError, reload} = useLoad<Listing>("/bidnet/contracts");
  const [busy, setBusy] = useState(false);
  async function draft(awardId: string) {
    setBusy(true);
    try { const c = await api.request<Contract>("/bidnet/contracts", "POST", {award_id: awardId}); reload(); setSelected(c.id); } catch (e) { setError(e); } finally { setBusy(false); }
  }
  return <BidnetPage title="POs & contracts" intro="Contracts start from the winning bid of an approved award. Any change from the bid needs a reason, and every submitted version is kept.">
    <ErrorMessage error={error}/>
    {!!data?.awards_ready.length && <section className="bn-card"><h2><FilePlus2 aria-hidden="true"/>Approved awards without a contract</h2>
      <ul className="bn-list">{data.awards_ready.map(a => <li key={a.award_id}><span><strong>{a.auction_title}</strong><small>{a.auction_code} · {a.supplier}</small></span>
        <Button size="sm" disabled={busy} onClick={() => draft(a.award_id)}>Draft contract</Button></li>)}</ul></section>}
    <section className="bn-card" aria-labelledby="bn-list"><h2 id="bn-list"><FileSignature aria-hidden="true"/>Contracts and POs from auctions</h2>
      {data && !data.items.length && <p className="bn-muted">No contracts yet. Approve an award first (Supplier comparison → Submit for approval → Approvals).</p>}
      {!!data?.items.length && <div className="bn-scroll"><table className="bn-table"><thead><tr><th>Contract</th><th>PO</th><th>Supplier</th><th>Auction</th><th className="num">Value (excl. GST)</th><th>Status</th><th/></tr></thead>
        <tbody>{data.items.map(c => <tr key={c.id} className={c.id === selected ? "is-best" : undefined}><td>{c.code} <small className="bn-muted">v{c.current}</small></td><td>{c.purchase_order_code ?? "—"}</td><td>{c.supplier}</td><td>{c.auction_code}</td>
          <td className="num">{inr(c.subtotal)}</td><td><StatusBadge status={c.status}>{CONTRACT_STATUS[c.status]}</StatusBadge></td>
          <td><Button variant="text" size="sm" onClick={() => setSelected(c.id)}>Open</Button></td></tr>)}</tbody></table></div>}
    </section>
    {selected && <Editor key={selected} id={selected} onChanged={reload}/>}
  </BidnetPage>;
}

function Editor({id, onChanged}: {id: string; onChanged: () => void}) {
  const {data, setData, error, setError} = useLoad<Contract>(`/bidnet/contracts/${id}`);
  const [note, setNote] = useState("");
  if (!data) return <ErrorMessage error={error}/>;
  // The form starts again from the saved contract each time the server returns a new version.
  return <ContractForm key={data.version} id={id} data={data} error={error} note={note} onError={e => { setError(e); setNote(""); }}
    onSaved={(d, n) => { setData(d); setError(null); setNote(n); onChanged(); }}/>;
}

function ContractForm({id, data, error, note, onSaved, onError}: {id: string; data: Contract; error: unknown; note: string; onSaved: (d: Contract, note: string) => void; onError: (e: unknown) => void}) {
  const current = data.versions[data.versions.length - 1];
  const [terms, setTerms] = useState<Terms>(current.terms);
  const [lines, setLines] = useState<Line[]>(current.lines);
  const [label, setLabel] = useState("");
  const [reason, setReason] = useState(current.change_reason);
  const [days, setDays] = useState(2);
  const [busy, setBusy] = useState(false);
  const t = contractTotals(lines, terms);
  const changed = Math.abs(t.subtotal - num(data.award_amount)) > 0.005;
  const submitted = data.steps.some(s => s.number === data.current);
  const edit = data.can_edit;
  const set = (k: keyof Terms) => (e: React.ChangeEvent<HTMLInputElement>) => setTerms({...terms, [k]: e.target.value});
  async function run(fn: () => Promise<Contract>, done: string) {
    setBusy(true);
    try { onSaved(await fn(), done); } catch (e) { onError(e); setBusy(false); }
  }
  const save = () => run(() => api.request<Contract>(`/bidnet/contracts/${id}`, "PUT", {version: data.version, label, change_reason: reason,
    terms: {effective_on: terms.effective_on, deliver_to: terms.deliver_to, delivery: terms.delivery, payment: terms.payment, warranty: terms.warranty, freight: terms.freight || "0", other_charges: terms.other_charges || "0"},
    lines: lines.map(l => ({source_line_id: l.source_line_id, quantity: l.quantity, unit_price: l.unit_price}))}), submitted ? "Saved as a new version." : "Draft saved.");
  async function upload(files: FileList | null) {
    for (const f of Array.from(files ?? [])) { const form = new FormData(); form.append("file", f); await run(() => api.request<Contract>(`/bidnet/contracts/${id}/documents`, "POST", form), `${f.name} attached.`); }
  }
  return <>
    <ErrorMessage error={error}/>
    <div className="bn-grid-2">
      <section className="bn-card" aria-labelledby="bn-h"><h2 id="bn-h"><FileText aria-hidden="true"/>Header · {data.code} · version {data.current}</h2>
        <div className="bn-form"><label>PO number<input value={data.purchase_order_code ?? "—"} readOnly/></label><label>Supplier<input value={data.supplier} readOnly/></label>
          <label>Auction reference<input value={`${data.auction_code} · ${data.auction_title}`} readOnly/></label><label>Currency<input value={terms.currency} readOnly/></label>
          <label>Effective date<input type="date" disabled={!edit} value={terms.effective_on} onChange={set("effective_on")}/></label><label>Deliver to<input disabled={!edit} value={terms.deliver_to} onChange={set("deliver_to")}/></label></div>
        <p className="bn-muted">Status: <StatusBadge status={data.status}>{CONTRACT_STATUS[data.status]}</StatusBadge> · drafted by {data.created_by}{data.chain_name ? ` · approval chain: ${data.chain_name}` : ""}</p>
      </section>
      <section className="bn-card" aria-labelledby="bn-t"><h2 id="bn-t"><ReceiptText aria-hidden="true"/>Commercial terms</h2>
        <div className="bn-form"><label>Winning bid (delivered, excl. GST)<input value={inr2(data.award_amount)} readOnly/></label><label>Payment terms<input disabled={!edit} value={terms.payment} onChange={set("payment")}/></label>
          <label>Freight (₹)<input type="number" min={0} step="0.01" disabled={!edit} value={terms.freight} onChange={set("freight")}/></label>
          <label>Other charges (₹)<input type="number" min={0} step="0.01" disabled={!edit} value={terms.other_charges} onChange={set("other_charges")}/></label>
          <label className="is-wide">Delivery terms<input disabled={!edit} value={terms.delivery} onChange={set("delivery")}/></label><label className="is-wide">Warranty<input disabled={!edit} value={terms.warranty} onChange={set("warranty")}/></label></div>
      </section>
    </div>
    <section className="bn-card" aria-labelledby="bn-l"><h2 id="bn-l"><ListOrdered aria-hidden="true"/>Line items</h2>
      <div className="bn-scroll"><table className="bn-table"><thead><tr><th>Item / description</th><th className="num">Quantity</th><th>UOM</th><th className="num">Unit price (₹)</th><th className="num">GST</th><th className="num">Line total</th></tr></thead>
        <tbody>{lines.map((l, i) => <tr key={l.source_line_id}><td>{l.item}{l.product_code && <small className="bn-muted"> · {l.product_code}</small>}</td>
          <td className="num"><input type="number" min={0} disabled={!edit} aria-label={`Quantity of ${l.item}`} value={l.quantity} onChange={e => setLines(lines.map((x, j) => j === i ? {...x, quantity: e.target.value} : x))}/></td><td>{l.uom}</td>
          <td className="num"><input type="number" min={0} step="0.01" disabled={!edit} aria-label={`Unit price of ${l.item}`} value={l.unit_price} onChange={e => setLines(lines.map((x, j) => j === i ? {...x, unit_price: e.target.value} : x))}/></td>
          <td className="num">{num(l.tax_rate)}%</td><td className="num">{inr2(num(l.quantity) * num(l.unit_price))}</td></tr>)}</tbody>
        <tfoot><tr><td colSpan={5}>Subtotal incl. freight and charges</td><td className="num">{inr2(t.subtotal)}</td></tr><tr><td colSpan={5}>GST</td><td className="num">{inr2(t.tax)}</td></tr>
          <tr><td colSpan={5}>Total</td><td className="num">{inr2(t.total)}</td></tr></tfoot></table></div>
      {changed && <p className="bn-sla is-soon">The subtotal differs from the winning bid ({inr2(data.award_amount)}) by {inr2(t.subtotal - num(data.award_amount))}. Approvers will see this change and its reason.</p>}
      {edit && <div className="bn-form">{changed && <label className="is-wide">Reason for the change (required)<textarea value={reason} onChange={e => setReason(e.target.value)}/></label>}
        {submitted && <label className="is-wide">What changed in this version<input value={label} onChange={e => setLabel(e.target.value)} placeholder="e.g. Payment terms updated"/></label>}</div>}
    </section>
    <section className="bn-card" aria-labelledby="bn-docs"><h2 id="bn-docs"><Paperclip aria-hidden="true"/>Documents</h2>
      {!current.documents.length && <p className="bn-muted">No documents attached.</p>}
      <ul className="bn-list">{current.documents.map(d => <li key={d.id}><a href={`/api/bidnet/contracts/${id}/documents/${d.id}`}>{d.filename}</a>
        {edit && !submitted && <button type="button" className="button-text" disabled={busy} onClick={() => run(() => api.request<Contract>(`/bidnet/contracts/${id}/documents/${d.id}/remove`, "POST", {version: data.version}), `${d.filename} removed.`)}>Remove</button>}</li>)}</ul>
      {edit && <label className="bn-muted">Attach the draft contract or supporting documents (PDF, Word, Excel, images; up to 10 MB) <input type="file" multiple disabled={busy} onChange={e => { void upload(e.target.files); e.target.value = ""; }}/></label>}
      <div className="bn-actions">
        {edit && <Button variant="secondary" disabled={busy} onClick={save}>{submitted ? "Save as new version" : "Save draft"}</Button>}
        {edit && !submitted && <Button disabled={busy} onClick={() => run(() => api.request<Contract>(`/bidnet/contracts/${id}/submit`, "POST", {version: data.version}), "Sent for approval.")}>Submit for approval</Button>}
        {data.can_send && <><label className="bn-muted">Supplier has<input type="number" min={1} max={30} value={days} onChange={e => setDays(Number(e.target.value))} style={{width: 60, margin: "0 6px"}}/>days to respond</label>
          <Button icon={Send} disabled={busy} onClick={() => run(() => api.request<Contract>(`/bidnet/contracts/${id}/send`, "POST", {version: data.version, respond_in_days: days}), "Sent to the supplier.")}>Send to supplier</Button></>}
        <Link className="button-text" href={`/bidnet/contracts/approval?id=${id}`}>Approval workflow and versions →</Link></div>
      {data.respond_by && <p className="bn-muted">Supplier to respond by {formatDateTime(data.respond_by)}.</p>}
      {data.response.history?.length ? <ul className="bn-list">{data.response.history.map((h, i) => <li key={i}><span>{h.text}</span><small>{formatDateTime(h.at)}</small></li>)}</ul> : null}
      {data.signed_copy && <p><a href={`/api/bidnet/contracts/${id}/documents/signed`}>Signed copy: {data.signed_copy.filename}</a></p>}
      {note && <p className="bn-note" role="status">{note}</p>}
    </section>
  </>;
}
