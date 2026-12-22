"use client";
/* PO / contract drafted from an approved award: header, commercial terms, line items, documents, submit, send. */
import Link from "next/link";
import {useState} from "react";
import {AlertTriangle, FilePlus2, FileSignature, FileText, ListOrdered, Lock, Paperclip, Plus, Printer, RotateCcw, Send, Trash2, UserCheck} from "lucide-react";
import {Button} from "@/components/ui/form";
import {StatusBadge} from "@/components/ui/display";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {api} from "@/lib/api";
import {formatDateTime} from "@/lib/format";
import {BidnetPage} from "./shell";
import {CONTRACT_STATUS, DEVIATION_KIND, DOC_TYPES, QUOTE_STATE, contractTotals, inr, inr2, num, useLoad, type Contract, type ContractSummary, type Line, type Terms} from "./common";

type Lookup = {id: string; name: string; code: string};

type Listing = {items: ContractSummary[]; awards_ready: {award_id: string; auction_code: string; auction_title: string; supplier: string}[]};

export function BidnetContracts({contractId}: {contractId?: string}) {
  const [selected, setSelected] = useState(contractId);
  const {data, error, setError, reload} = useLoad<Listing>("/bidnet/contracts");
  const [busy, setBusy] = useState(false);
  async function draft(awardId: string) {
    setBusy(true);
    try { const c = await api.request<Contract>("/bidnet/contracts", "POST", {award_id: awardId}); reload(); setSelected(c.id); } catch (e) { setError(e); } finally { setBusy(false); }
  }
  return <BidnetPage title="POs & contracts" intro="Contracts start from the winning bid of an approved award, with the sourcing event's terms locked. Prices stay as bid; quantities may move within the company tolerance; extra items need the supplier's quote. Every submitted version is kept.">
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
  const terms: Terms = current.terms;
  const rules = data.contract_rules ?? {quantity_tolerance: 10, extras_cap: 20};
  const [lines, setLines] = useState<Line[]>(current.lines);
  const [label, setLabel] = useState("");
  const [reason, setReason] = useState(current.change_reason);
  const [days, setDays] = useState(rules.respond_days ?? 2);
  const [busy, setBusy] = useState(false);
  const [found, setFound] = useState<Lookup[]>([]);
  const [choices, setChoices] = useState<Record<string, "accept" | "drop">>({});
  const t = contractTotals(lines, terms);
  const awarded = lines.filter(l => l.source_line_id);
  const extras = lines.filter(l => !l.source_line_id);
  const qtyChanged = awarded.some(l => num(l.quantity) !== num(l.bid_quantity ?? l.quantity));
  const needReason = qtyChanged || extras.length > 0;
  const submitted = data.steps.some(s => s.number === data.current);
  const edit = data.can_edit;
  const unagreed = extras.filter(l => l.quote_state !== "accepted");
  const toQuote = extras.filter(l => (l.quote_state ?? "draft") === "draft");
  const cap = t.bid * rules.extras_cap / 100;
  const range = (l: Line) => { const b = num(l.bid_quantity ?? l.quantity), f = rules.quantity_tolerance / 100; return [b * (1 - f), b * (1 + f)]; };
  const setLine = (i: number, patch: Partial<Line>) => setLines(lines.map((x, j) => j === i ? {...x, ...patch} : x));
  async function search(i: number, value: string) {
    const hit = found.find(f => `${f.name} · ${f.code}` === value || f.name === value);
    setLine(i, {item: hit ? hit.name : value, product_id: hit?.id ?? null, product_code: hit?.code ?? "", quote_state: "draft"});
    if (!hit && value.trim().length >= 2) { try { setFound(await api.request<Lookup[]>(`/masters/lookups/products?q=${encodeURIComponent(value.trim())}`)); } catch { setFound([]); } }
  }
  async function run(fn: () => Promise<Contract>, done: string) {
    setBusy(true);
    try { onSaved(await fn(), done); } catch (e) { onError(e); setBusy(false); }
  }
  const save = () => run(() => api.request<Contract>(`/bidnet/contracts/${id}`, "PUT", {version: data.version, label, change_reason: reason,
    lines: lines.map(l => l.source_line_id ? {source_line_id: l.source_line_id, quantity: l.quantity}
      : {line_id: l.line_id ?? "", product_id: l.product_id || null, description: l.description, quantity: l.quantity, target_price: l.target_price || null})}),
    submitted ? "Saved as a new version." : "Draft saved.");
  async function upload(files: FileList | null) {
    for (const f of Array.from(files ?? [])) { const form = new FormData(); form.append("file", f); await run(() => api.request<Contract>(`/bidnet/contracts/${id}/documents`, "POST", form), `${f.name} attached.`); }
  }
  const answered = extras.filter(l => l.quote_state === "quoted" || l.quote_state === "declined");
  const decide = () => run(() => api.request<Contract>(`/bidnet/contracts/${id}/quotes/decide`, "POST", {version: data.version,
    lines: answered.map(l => ({line_id: l.line_id, action: l.quote_state === "declined" ? "drop" : choices[l.line_id ?? ""] ?? "accept"}))}), "Quotes decided. The contract is a draft again.");
  const term = (k: string, v: string | undefined) => <li><span>{k}</span><strong style={{whiteSpace: "pre-wrap"}}>{v || "—"}</strong></li>;
  return <>
    <ErrorMessage error={error}/>
    <div className="bn-grid-2">
      <section className="bn-card" aria-labelledby="bn-h"><h2 id="bn-h"><FileText aria-hidden="true"/>Header · {data.code} · version {data.current}</h2>
        <ul className="bn-list">{term("Document type", (data.doc_types ?? DOC_TYPES)[terms.doc_type ?? "contract"])}{term("PO number", `${data.purchase_order_code ?? "—"}${data.purchase_order_status ? ` (${data.purchase_order_status.replaceAll("_", " ")})` : ""}`)}
          {term("Supplier", data.supplier)}{term("Auction reference", `${data.auction_code} · ${data.auction_title}`)}{term("Currency", terms.currency)}
          {term("Effective date", terms.effective_on || "On the supplier's signature")}{term("Deliver to", terms.deliver_to)}</ul>
        {terms.parties && <div className="bn-grid-2">{(["buyer", "supplier"] as const).map(k => <div key={k}><h3 className="bn-muted">{k === "buyer" ? "Buyer" : "Supplier"}</h3>
          <p style={{margin: 0}}><strong>{terms.parties![k].name}</strong><br/><small>{terms.parties![k].address || "No address on record"}</small><br/>
            <small className={terms.parties![k].gstin ? undefined : "bn-sla is-soon"}>GSTIN {terms.parties![k].gstin || "missing"}</small> · <small>PAN {terms.parties![k].pan || "—"}</small></p></div>)}</div>}
        <p className="bn-muted">Tax details are taken from Company settings and the supplier master each time the draft is saved.</p>
        <p className="bn-muted">Status: <StatusBadge status={data.status}>{CONTRACT_STATUS[data.status]}</StatusBadge> · drafted by {data.created_by}{data.chain_name ? ` · approval chain: ${data.chain_name}` : ""}</p>
      </section>
      <section className="bn-card" aria-labelledby="bn-t"><h2 id="bn-t"><Lock aria-hidden="true"/>Terms from the sourcing event (locked)</h2>
        <ul className="bn-list">{term("Winning bid (delivered, excl. GST)", inr2(data.award_amount))}{term("Payment terms", terms.payment)}{term("Delivery", `${terms.delivery} · ${terms.delivery_terms ?? "FOR destination"}`)}
          {term("Freight and other charges", `${inr2(num(terms.freight) + num(terms.other_charges))} (as bid)`)}{term("Warranty", terms.warranty)}{term("Scope of supply", terms.scope)}
          {term("Terms and conditions", terms.conditions)}{term("Commercial terms", terms.commercial_terms)}
          {term("Bid valid until", terms.bid_valid_until ?? data.response.bid_valid_until)}</ul>
        {terms.bid_commitment && <p className="bn-note">{terms.bid_commitment}</p>}
        <p className="bn-muted">The bidders accepted these terms with {terms.source ?? "the auction"}. They cannot be changed here; the supplier may decline the contract instead. To change terms, run a new sourcing event.</p>
      </section>
    </div>
    <AfterAward id={id} data={data} busy={busy} run={run}/>
    <section className="bn-card" aria-labelledby="bn-l"><h2 id="bn-l"><ListOrdered aria-hidden="true"/>Line items</h2>
      <div className="bn-scroll"><table className="bn-table"><thead><tr><th>Item / description</th><th className="num">Quantity</th><th>UOM</th><th className="num">Unit price (₹)</th><th className="num">GST</th><th className="num">Line total</th><th/></tr></thead>
        <tbody>{lines.map((l, i) => { const [low, high] = range(l); return l.source_line_id ? <tr key={l.source_line_id}><td>{l.item}{l.product_code && <small className="bn-muted"> · {l.product_code}</small>}<br/>
            <small className="bn-muted">Awarded item · bid {num(l.bid_quantity ?? l.quantity).toLocaleString("en-IN")} · allowed {low.toLocaleString("en-IN")}–{high.toLocaleString("en-IN")}</small></td>
          <td className="num"><input type="number" min={low} max={high} disabled={!edit} aria-label={`Quantity of ${l.item}`} value={l.quantity} onChange={e => setLine(i, {quantity: e.target.value})}/></td><td>{l.uom}</td>
          <td className="num">{inr2(l.unit_price)}<br/><small className="bn-muted"><Lock aria-hidden="true" style={{width: 11}}/> as bid</small></td>
          <td className="num">{num(l.tax_rate)}%</td><td className="num">{inr2(num(l.quantity) * num(l.unit_price))}</td><td/></tr>
          : <tr key={l.line_id}><td>{l.product_id && !l.line_id?.startsWith("new-") ? <strong>{l.item}</strong> : <input list="bn-products" disabled={!edit} aria-label="Extra item from the item master" placeholder="Search the item master" value={l.item} onChange={e => void search(i, e.target.value)}/>}
              {l.product_code && <small className="bn-muted"> · {l.product_code}</small>}<br/>
              <small className="bn-sla is-soon">Extra item · {QUOTE_STATE[l.quote_state ?? "draft"]}</small>{l.supplier_note && <><br/><small className="bn-muted">Supplier: “{l.supplier_note}”</small></>}
              {edit && <input aria-label="Specification for the supplier" placeholder="Specification for the supplier (optional)" value={l.description} onChange={e => setLine(i, {description: e.target.value})}/>}</td>
            <td className="num"><input type="number" min={0} disabled={!edit} aria-label={`Quantity of ${l.item || "extra item"}`} value={l.quantity} onChange={e => setLine(i, {quantity: e.target.value})}/></td>
            <td>{l.uom || "—"}</td>
            <td className="num">{l.quote_state === "quoted" || l.quote_state === "accepted" ? inr2(l.unit_price) : "Supplier quotes"}<br/>
              {edit ? <input type="number" min={0} step="0.01" aria-label={`Target price of ${l.item || "extra item"}`} placeholder="Target (optional)" value={l.target_price ?? ""} onChange={e => setLine(i, {target_price: e.target.value})}/>
                : l.target_price ? <small className="bn-muted">target {inr2(l.target_price)}</small> : null}</td>
            <td className="num">{num(l.tax_rate)}%</td>
            <td className="num">{l.quote_state === "accepted" ? inr2(num(l.quantity) * num(l.unit_price)) : <small className="bn-muted">not counted</small>}
              {data.status === "extras_quoted" && l.quote_state === "quoted" && <select aria-label={`Decision on ${l.item}`} value={choices[l.line_id ?? ""] ?? "accept"} onChange={e => setChoices({...choices, [l.line_id ?? ""]: e.target.value as "accept" | "drop"})}><option value="accept">Accept quote</option><option value="drop">Drop item</option></select>}
              {data.status === "extras_quoted" && l.quote_state === "declined" && <small className="bn-sla is-overdue">Will be dropped</small>}</td>
            <td>{edit && <button type="button" className="button-text" aria-label={`Remove ${l.item || "extra item"}`} onClick={() => setLines(lines.filter((_, j) => j !== i))}><Trash2 aria-hidden="true" style={{width: 15}}/></button>}</td></tr>; })}</tbody>
        <tfoot><tr><td colSpan={5}>Subtotal incl. freight and charges</td><td className="num">{inr2(t.subtotal)}</td><td/></tr><tr><td colSpan={5}>GST</td><td className="num">{inr2(t.tax)}</td><td/></tr>
          <tr><td colSpan={5}>Total</td><td className="num">{inr2(t.total)}</td><td/></tr></tfoot></table></div>
      <datalist id="bn-products">{found.map(f => <option key={f.id} value={`${f.name} · ${f.code}`}/>)}</datalist>
      {edit && <div className="bn-actions"><Button variant="secondary" size="sm" icon={Plus} disabled={extras.length >= 50}
        onClick={() => setLines([...lines, {extra: true, line_id: `new-${Math.random().toString(36).slice(2)}`, item: "", description: "", product_code: "", quantity: "1", uom: "", unit_price: "0", tax_rate: "0", quote_state: "draft", target_price: ""}])}>Add extra item from the item master</Button>
        <span className="bn-muted">Prices stay exactly as bid. Quantities may change by up to {rules.quantity_tolerance}% of the bid. Extra items need the supplier&apos;s quote and may add at most {rules.extras_cap}% of the awarded items ({inr2(cap)}).</span></div>}
      {qtyChanged && <p className="bn-sla is-soon">The awarded items now total {inr2(t.awarded)}, against {inr2(data.award_amount)} in the winning bid ({inr2(t.awarded - num(data.award_amount))}).</p>}
      {t.extra > 0 && <p className="bn-sla is-soon">Agreed extra items add {inr2(t.extra)} (cap {inr2(cap)}).</p>}
      {unagreed.length > 0 && <p className="bn-sla is-soon">{unagreed.length} extra item(s) have no agreed price yet. They are not counted, and the contract cannot go for approval until the supplier quotes them and you accept, or you remove them.</p>}
      {edit && <div className="bn-form">{needReason && <label className="is-wide">Reason for approvers (required: {[qtyChanged && "quantities changed", extras.length > 0 && "extra items"].filter(Boolean).join(", ")})<textarea value={reason} onChange={e => setReason(e.target.value)}/></label>}
        {submitted && <label className="is-wide">What changed in this version<input value={label} onChange={e => setLabel(e.target.value)} placeholder="e.g. Quantities adjusted"/></label>}</div>}
    </section>
    <section className="bn-card" aria-labelledby="bn-docs"><h2 id="bn-docs"><Paperclip aria-hidden="true"/>Documents</h2>
      {!current.documents.length && <p className="bn-muted">No documents attached.</p>}
      <ul className="bn-list">{current.documents.map(d => <li key={d.id}><a href={`/api/bidnet/contracts/${id}/documents/${d.id}`}>{d.filename}</a>
        {edit && !submitted && <button type="button" className="button-text" disabled={busy} onClick={() => run(() => api.request<Contract>(`/bidnet/contracts/${id}/documents/${d.id}/remove`, "POST", {version: data.version}), `${d.filename} removed.`)}>Remove</button>}</li>)}</ul>
      {edit && <label className="bn-muted">Attach the draft contract or supporting documents (PDF, Word, Excel, images; up to 10 MB) <input type="file" multiple disabled={busy} onChange={e => { void upload(e.target.files); e.target.value = ""; }}/></label>}
      <div className="bn-actions">
        {edit && <Button variant="secondary" disabled={busy} onClick={save}>{submitted ? "Save as new version" : "Save draft"}</Button>}
        {edit && !submitted && toQuote.length > 0 && <Button variant="secondary" icon={Send} disabled={busy} onClick={() => run(() => api.request<Contract>(`/bidnet/contracts/${id}/quotes/request`, "POST", {version: data.version, respond_in_days: days}), "Sent to the supplier for a quote.")}>Ask supplier to quote {toQuote.length} extra item(s)</Button>}
        {edit && !submitted && <Button disabled={busy || unagreed.length > 0} onClick={() => run(() => api.request<Contract>(`/bidnet/contracts/${id}/submit`, "POST", {version: data.version}), "Sent for approval.")}>Submit for approval</Button>}
        {data.status === "extras_quoted" && <Button disabled={busy} onClick={decide}>Confirm quote decisions</Button>}
        {(data.can_send || (edit && toQuote.length > 0 && !submitted)) && <label className="bn-muted">Supplier has<input type="number" min={1} max={30} value={days} onChange={e => setDays(Number(e.target.value))} style={{width: 60, margin: "0 6px"}}/>days to respond</label>}
        {data.can_send && <Button icon={Send} disabled={busy} onClick={() => run(() => api.request<Contract>(`/bidnet/contracts/${id}/send`, "POST", {version: data.version, respond_in_days: days}), "Sent to the supplier.")}>Send to supplier</Button>}
        <Link className="button-text" href={`/bidnet/contracts/approval?id=${id}`}>Approval workflow and versions →</Link>
        <Link className="button-text" href={`/bidnet/contracts/print?id=${id}`} target="_blank"><Printer aria-hidden="true" style={{width: 14}}/> Print / PDF</Link></div>
      {data.status === "extras_quote" && <p className="bn-note">Waiting for the supplier&apos;s quote on the extra items{data.respond_by ? ` (by ${formatDateTime(data.respond_by)})` : ""}.</p>}
      {data.purchase_order_code && !["accepted", "not_accepted", "cancelled"].includes(data.status) && <p className="bn-muted">Purchase order {data.purchase_order_code} stays a draft until the supplier signs. At signature it is updated to the signed quantities and agreed extras; only then can it be released.</p>}
      {data.respond_by && data.status === "sent" && <p className="bn-muted">Supplier to respond by {formatDateTime(data.respond_by)}.</p>}
      {data.response.history?.length ? <ul className="bn-list">{data.response.history.map((h, i) => <li key={i}><span>{h.text}</span><small>{formatDateTime(h.at)}</small></li>)}</ul> : null}
      {data.response.signature && <p className="bn-note">E-signed by {data.response.signature.name} ({data.response.signature.title}) on {formatDateTime(data.response.signature.at)} with a one-time code sent by {data.response.signature.method === "sms_otp" ? "SMS" : "email"} to {data.response.signature.sent_to ?? data.response.signature.email}. Version {data.response.signature.version_number} · fingerprint <code style={{wordBreak: "break-all"}}>{data.response.signature.document_sha256}</code></p>}
      {!!data.response.attachments?.length && <p className="bn-muted">Supplier files: {data.response.attachments.map((f, i) => <span key={f.id}>{i ? ", " : ""}<a href={`/api/bidnet/contracts/${id}/documents/${f.id}`}>{f.filename}</a></span>)}</p>}
      {data.signed_copy && <p><a href={`/api/bidnet/contracts/${id}/documents/signed`}>Signed copy: {data.signed_copy.filename}</a></p>}
      {note && <p className="bn-note" role="status">{note}</p>}
    </section>
  </>;
}

/** The winner did not sign (or the award is withdrawn): the reason, then award the next bidder or run a new event. */
function AfterAward({id, data, busy, run}: {id: string; data: Contract; busy: boolean; run: (fn: () => Promise<Contract>, done: string) => Promise<void>}) {
  const [pick, setPick] = useState(data.next_candidates?.[0]?.supplier_id ?? "");
  const [why, setWhy] = useState("");
  const [withdrawing, setWithdrawing] = useState(false);
  const [reason, setReason] = useState("");
  const na = data.response.not_accepted, step = data.response.next_step;
  const candidates = data.next_candidates ?? [];
  const rules = data.contract_rules;
  if (data.status === "cancelled") return <section className="bn-card"><h2><AlertTriangle aria-hidden="true"/>Award withdrawn</h2>
    <p className="bn-muted">This contract and its purchase order {data.purchase_order_code ?? ""} were cancelled together and are kept for audit. You can start a revision of the auction (a new event).</p>
    <div className="bn-actions"><Link className="button-secondary" href={`/auctions?open=${data.auction_id}`}><RotateCcw aria-hidden="true" style={{width: 14}}/> Open the auction</Link></div></section>;
  if (data.status !== "not_accepted") {
    if (!data.can_withdraw || !data.can_award) return null;
    return <section className="bn-card"><h2><AlertTriangle aria-hidden="true"/>Withdraw the award</h2>
      <p className="bn-muted">Use this when the supplier withdraws after the award or the award must be cancelled. The award, this contract and its draft PO are cancelled together and kept for audit. To record the supplier&apos;s withdrawal as a deviation, add it on Supplier comparison.</p>
      {!withdrawing ? <div className="bn-actions"><Button variant="danger" size="sm" disabled={busy} onClick={() => setWithdrawing(true)}>Withdraw award…</Button></div>
        : <div className="bn-form"><label className="is-wide">Why is the award withdrawn? (at least 10 characters)<textarea value={reason} onChange={e => setReason(e.target.value)}/></label>
          <div className="bn-actions"><Button variant="danger" disabled={busy || reason.trim().length < 10} onClick={() => run(() => api.request<Contract>(`/bidnet/contracts/${id}/withdraw`, "POST", {version: data.version, reason}), "Award withdrawn; contract and PO cancelled.")}>Confirm withdrawal</Button>
            <Button variant="secondary" disabled={busy} onClick={() => setWithdrawing(false)}>Back</Button></div></div>}
    </section>;
  }
  return <section className="bn-card" aria-labelledby="bn-na"><h2 id="bn-na"><AlertTriangle aria-hidden="true"/>Not accepted by the supplier</h2>
    {na && <p><strong>{DEVIATION_KIND[na.kind] ?? na.kind}</strong>: {na.reason} <small className="bn-muted">({formatDateTime(na.at)})</small></p>}
    <p className="bn-muted">The draft purchase order {data.purchase_order_code ?? ""} was cancelled and kept for audit. {na?.within_validity === false ? "The bid validity had passed, so no deviation was recorded." : "A deviation was recorded against the supplier."}</p>
    {step ? <p className="bn-note">{step.kind === "next_bidder" ? `${step.by} awarded the next bidder (${step.supplier}). The new award is waiting for a fresh award approval in Approvals; its contract is drafted when it is approved.` : `${step.by} chose to run a new event${step.note ? `: ${step.note}` : ""}.`}</p>
      : data.can_next_step && <>
        <div className="bn-form"><label className="is-wide">Justification for the next step (at least 10 characters; approvers see it)<textarea value={why} onChange={e => setWhy(e.target.value)}/></label></div>
        <h3>Award to next bidder</h3>
        {rules?.next_bidder === false ? <p className="bn-muted">This auction&apos;s rules do not allow awarding the next bidder. Run a new event.</p>
          : !candidates.length ? <p className="bn-muted">No other ranked supplier within rank {rules?.next_bidder_depth ?? 3} can be awarded. Run a new event.</p>
          : <><p className="bn-muted">At the supplier&apos;s own bid price. A fresh compliance check and a fresh award approval follow; the new contract and PO are drafted when the award is approved.</p>
            <div className="bn-scroll"><table className="bn-table"><thead><tr><th/><th>Rank</th><th>Supplier</th><th className="num">Bid (delivered, excl. GST)</th><th className="num">Recorded deviations</th></tr></thead>
              <tbody>{candidates.map(c => <tr key={c.supplier_id} className={c.supplier_id === pick ? "is-best" : undefined}>
                <td><input type="radio" name="bn-next" aria-label={`Choose ${c.supplier}`} checked={c.supplier_id === pick} onChange={() => setPick(c.supplier_id)}/></td>
                <td>{c.rank}</td><td>{c.supplier}</td><td className="num">{inr2(c.total)}</td><td className="num">{c.deviations || "None"}</td></tr>)}</tbody></table></div>
            <div className="bn-actions"><Button icon={UserCheck} disabled={busy || !pick || why.trim().length < 10}
              onClick={() => run(() => api.request<Contract>(`/bidnet/contracts/${id}/next-bidder`, "POST", {version: data.version, supplier_id: pick, justification: why}), "Next bidder awarded; sent for award approval.")}>Award to next bidder</Button></div></>}
        <h3>Or run a new event</h3>
        <p className="bn-muted">Record the decision here, then open the auction and choose “Start revision”.</p>
        <div className="bn-actions"><Button variant="secondary" icon={RotateCcw} disabled={busy || why.trim().length < 10}
          onClick={() => run(() => api.request<Contract>(`/bidnet/contracts/${id}/new-event`, "POST", {version: data.version, justification: why}), "Decision recorded. Open the auction to start a revision.")}>Run a new event</Button>
</div>
      </>}
    <div className="bn-actions"><Link className="button-text" href={`/auctions?open=${data.auction_id}`}>Open the auction →</Link></div>
  </section>;
}
