"use client";
/* Supplier side of BIDNET: the supplier's dashboard (win rate, rank, closing soon, invitations, auctions, results,
   tasks, questions and disputes) and accepting a contract / PO with an e-signature confirmed by a one-time code. */
import Link from "next/link";
import {useState} from "react";
import {BellRing, CheckCircle2, ClipboardCheck, FileSignature, Gavel, History, KeyRound, Mail, MessageSquarePlus, MessagesSquare, Paperclip, Printer, RotateCcw, Trophy} from "lucide-react";
import {Button} from "@/components/ui/form";
import {StatusBadge} from "@/components/ui/display";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {api} from "@/lib/api";
import {formatDateTime} from "@/lib/format";
import {BidnetPage} from "./shell";
import {CONTRACT_STATUS, DOC_TYPES, QUOTE_STATE, deadline, inr2, num, useLoad, type ContractSummary, type FileRef, type Line, type Signature, type Terms} from "./common";
import {Badges, KIND, Reply, TAGS, Thread, messageForm, useThreads, waitingText, type Case} from "./disputes";

type Home = {supplier: string; invitations: {auction_id: string; code: string; title: string; status: string; qualification: string}[];
  auctions: {auction_id: string; code: string; title: string; status: string; phase: string; closes_at: string | null; rank: number | null}[];
  results: {auction_id: string; code: string; title: string; outcome: "won" | "lost" | "pending"}[];
  tasks: {kind: "contract" | "case"; id: string; text: string; due_at: string | null}[]; contracts: ContractSummary[];
  stats: {won: number; lost: number; win_rate: number | null; average_rank: number | null; ranked_in: number; closing_soon: number; live: number}};

export function BidnetSupplierHome() {
  const {data, error} = useLoad<Home>("/supplier/bidnet/overview");
  return <BidnetPage side="supplier" back={false} title="BIDNET" intro={data ? `${data.supplier}: invitations, auctions, results, contracts to answer, and your questions to the buyer.` : "Loading…"}>
    <ErrorMessage error={error}/>
    {data && <div className="bn-grid" role="list" aria-label="Your numbers">
      <section className="bn-card" role="listitem"><h2><Trophy aria-hidden="true"/>Win rate</h2><p className="bn-big">{data.stats.win_rate === null ? "—" : `${data.stats.win_rate}%`}</p>
        <p className="bn-muted">{data.stats.won} won · {data.stats.lost} not selected (awards decided so far)</p></section>
      <section className="bn-card" role="listitem"><h2><Gavel aria-hidden="true"/>Average rank</h2><p className="bn-big">{data.stats.average_rank ?? "—"}</p>
        <p className="bn-muted">{data.stats.ranked_in ? `Your current rank across ${data.stats.ranked_in} live auction${data.stats.ranked_in > 1 ? "s" : ""}` : "Shown once you bid in a live auction"}</p></section>
      <section className="bn-card" role="listitem"><h2><BellRing aria-hidden="true"/>Closing soon</h2><p className="bn-big">{data.stats.closing_soon}</p>
        <p className="bn-muted">Auctions closing in the next 2 hours · {data.stats.live} live now</p></section>
    </div>}
    {data && <div className="bn-grid">
      <section className="bn-card" aria-labelledby="sd-i"><h2 id="sd-i"><Mail aria-hidden="true"/>Invitations</h2>
        {!data.invitations.length && <p className="bn-muted">No open invitations.</p>}
        <ul className="bn-list">{data.invitations.map(i => <li key={i.auction_id}><span><strong>{i.title}</strong><small>{i.code} · qualification {i.qualification}</small></span><Link href="/supplier/auctions">Review</Link></li>)}</ul></section>
      <section className="bn-card" aria-labelledby="sd-l"><h2 id="sd-l"><Gavel aria-hidden="true"/>Live and upcoming auctions</h2>
        {!data.auctions.length && <p className="bn-muted">None right now.</p>}
        <ul className="bn-list">{data.auctions.map(a => { const live = a.status === "live"; return <li key={a.auction_id}><span><strong>{a.code} · {a.title}</strong>
          <small>{live ? "Live" : "Upcoming"}{a.rank ? ` · your rank ${a.rank}` : ""}{a.closes_at ? ` · closes ${formatDateTime(a.closes_at)}` : ""}</small></span>
          <Link className={live ? "button-primary" : undefined} href="/supplier/auctions">{live ? "Bid now" : "Open"}</Link></li>; })}</ul></section>
      <section className="bn-card" aria-labelledby="sd-r"><h2 id="sd-r"><Trophy aria-hidden="true"/>Results</h2>
        {!data.results.length && <p className="bn-muted">No results yet.</p>}
        <ul className="bn-list">{data.results.map(r => <li key={r.auction_id}><span><strong>{r.title}</strong><small>{r.code}</small></span>
          {r.outcome === "won" ? <StatusBadge status="won" tone="success">Won</StatusBadge> : r.outcome === "lost" ? <StatusBadge status="lost" tone="neutral">Not selected</StatusBadge> : <StatusBadge status="pending">Award pending</StatusBadge>}</li>)}</ul></section>
      <section className="bn-card" aria-labelledby="sd-t"><h2 id="sd-t"><BellRing aria-hidden="true"/>Tasks</h2>
        {!data.tasks.length && <p className="bn-muted">Nothing to do.</p>}
        <ul className="bn-list">{data.tasks.map(t => { const d = deadline(t.due_at); return <li key={t.id}><span>{t.kind === "contract" ? <Link href={`/bidnet/supplier/po?id=${t.id}`}>{t.text}</Link> : <a href="#sd-q">{t.text}</a>}</span>
          <span className={`bn-sla is-${d.tone}`}>{d.text}</span></li>; })}</ul>
        {!!data.contracts.length && <><h3 className="bn-muted">Contracts</h3><ul className="bn-list">{data.contracts.map(c => <li key={c.id}><span><Link href={`/bidnet/supplier/po?id=${c.id}`}>{c.code}</Link><small>{c.auction_title} · {inr2(c.subtotal)}</small></span>
          <StatusBadge status={c.status}>{CONTRACT_STATUS[c.status]}</StatusBadge></li>)}</ul></>}</section>
    </div>}
    {data && <SupplierCases home={data}/>}
  </BidnetPage>;
}

function SupplierCases({home}: {home: Home}) {
  const {data, error, setError, reload} = useLoad<{items: Case[]}>("/supplier/bidnet/cases");
  const [openId, setOpenId] = useState<string>();
  const [form, setForm] = useState<{kind: Case["kind"]; ref: string; subject: string; body: string; tag: string} | null>(null);
  const [reason, setReason] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const {shown, controls} = useThreads(data?.items ?? []);
  const t = shown.find(x => x.id === openId) ?? shown[0];
  const refs = [...home.invitations, ...home.auctions, ...home.results].reduce<Record<string, string>>((m, a) => ({...m, [`a:${a.auction_id}`]: `${a.code} · ${a.title}`}), {});
  home.contracts.forEach(c => { refs[`c:${c.id}`] = `${c.code} · ${c.auction_title}`; });
  async function run(fn: () => Promise<Case>) {
    setBusy(true);
    try { const c = await fn(); setOpenId(c.id); setForm(null); setReason(null); reload(); return true; } catch (e) { setError(e); return false; } finally { setBusy(false); }
  }
  return <section className="bn-card" id="sd-q" aria-labelledby="sd-qh"><h2 id="sd-qh"><MessagesSquare aria-hidden="true"/>Questions and disputes</h2>
    <ErrorMessage error={error}/>
    <div className="bn-actions"><Button variant="secondary" icon={MessageSquarePlus} onClick={() => setForm(form ? null : {kind: "clarification", ref: "", subject: "", body: "", tag: ""})}>Ask the buyer</Button></div>
    {form && <div className="bn-form">
      <label>Type<select value={form.kind} onChange={e => setForm({...form, kind: e.target.value as Case["kind"], ref: ""})}>{Object.entries(KIND).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
      <label>Tag<select value={form.tag} onChange={e => setForm({...form, tag: e.target.value})}><option value="">None</option>{TAGS.map(x => <option key={x}>{x}</option>)}</select></label>
      <label>About<select value={form.ref} onChange={e => setForm({...form, ref: e.target.value})}><option value="">Choose…</option>
        {Object.entries(refs).filter(([k]) => form.kind === "dispute" ? k.startsWith("c:") : true).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
      <label className="is-wide">Subject<input value={form.subject} maxLength={300} onChange={e => setForm({...form, subject: e.target.value})}/></label>
      <label className="is-wide">Message<textarea value={form.body} onChange={e => setForm({...form, body: e.target.value})}/></label>
      <div className="bn-actions"><Button disabled={busy || !form.ref || !form.subject.trim() || !form.body.trim()} onClick={() => run(() => api.request<Case>("/supplier/bidnet/cases", "POST",
        {kind: form.kind, subject: form.subject, body: form.body, tag: form.tag, ...(form.ref.startsWith("c:") ? {contract_id: form.ref.slice(2)} : {auction_id: form.ref.slice(2)})}))}>Send</Button></div></div>}
    {data && !data.items.length && <p className="bn-muted">No questions or disputes yet. Clarifications answered for all suppliers of your auctions also appear here.</p>}
    {!!data?.items.length && <>{controls}<div className="bn-thread">
      <div>{shown.map(x => { const w = waitingText(x, "supplier"); return <button key={x.id} type="button" className="bn-pick" aria-pressed={x.id === t?.id} onClick={() => setOpenId(x.id)}>
        <strong>#{x.code} · {KIND[x.kind]}</strong><span>{x.subject}</span><small>{x.contract_code ?? x.auction_code}</small><span><Badges c={x}/></span>
        {typeof w === "string" ? <span className="bn-muted">{w}</span> : <span className={`bn-sla is-${w.tone}`}>{w.text}</span>}</button>; })}</div>
      {t && <div><h3>#{t.code} · {t.subject}</h3><Thread c={t} viewer="supplier"/>
        {t.own && t.status === "open" && <Reply key={t.id + t.version} busy={busy} placeholder="Reply to the buyer"
          onSend={(body, files) => run(() => api.request<Case>(`/supplier/bidnet/cases/${t.id}/messages`, "POST", messageForm(t.version, body, files)))}/>}
        {t.own && t.status === "closed" && (reason === null ? <div className="bn-actions"><Button variant="secondary" icon={RotateCcw} onClick={() => setReason("")}>Reopen</Button></div>
          : <><label className="bn-muted">Why do you reopen it? (at least 10 characters)<textarea value={reason} onChange={e => setReason(e.target.value)}/></label>
            <div className="bn-actions"><Button disabled={busy || reason.trim().length < 10} onClick={() => run(() => api.request<Case>(`/supplier/bidnet/cases/${t.id}/reopen`, "POST", {version: t.version, reason}))}>Reopen thread</Button></div></>)}</div>}
    </div></>}
  </section>;
}

type SupplierContract = {id: string; code: string; status: string; version: number; number: number; auction_code: string; auction_title: string; purchase_order_code: string | null; buyer: string;
  terms: Terms; lines: Line[]; subtotal: string; tax: string; total: string; awarded_value: string; extra_value: string; respond_by: string | null; history: {at: string; text: string}[];
  decision?: string; document_sha256: string; signature: Signature | null; attachments: FileRef[]; signer_email: string; signer_phone: string; sms_ready: boolean; bid_value: string; signed_copy: {filename: string} | null};

export function BidnetSupplierPo({contractId}: {contractId?: string}) {
  const {data, setData, error, setError} = useLoad<SupplierContract>(contractId ? `/supplier/bidnet/contracts/${contractId}` : null);
  if (!contractId) return <BidnetPage side="supplier" title="Supplier acceptance" intro="Open a contract from your BIDNET tasks."><Link href="/bidnet/supplier">Go to BIDNET →</Link></BidnetPage>;
  if (!data) return <BidnetPage side="supplier" title="Supplier acceptance" intro="Loading…"><ErrorMessage error={error}/></BidnetPage>;
  const due = deadline(data.respond_by);
  const parties = data.terms.parties;
  const extras = data.lines.filter(l => l.extra);
  const quoting = data.status === "extras_quote" || data.status === "extras_quoted";
  return <BidnetPage side="supplier" title={quoting ? "Quote extra items" : "Supplier acceptance"} intro={quoting ? "The buyer asks for your price on items that were not in the auction. Quote a unit price or decline each one. Your auction prices do not change." : "Review the contract and sign it electronically with a one-time code sent to your email or mobile, or reject it with a reason."}>
    <ErrorMessage error={error}/>
    <div className="bn-grid-2">
      <section className="bn-card" aria-labelledby="sa-po"><h2 id="sa-po"><ClipboardCheck aria-hidden="true"/>{DOC_TYPES[data.terms.doc_type ?? "contract"]} {data.code} · version {data.number}{data.purchase_order_code ? ` · ${data.purchase_order_code}` : ""}</h2>
        {parties && <div className="bn-grid-2">{(["buyer", "supplier"] as const).map(k => <div key={k}><h3 className="bn-muted">{k === "buyer" ? "Buyer" : "Supplier (you)"}</h3>
          <p style={{margin: 0}}><strong>{parties[k].name}</strong><br/>{parties[k].address || "—"}<br/><small>GSTIN {parties[k].gstin || "—"} · PAN {parties[k].pan || "—"}</small></p></div>)}</div>}
        <ul className="bn-list"><li><span>From auction</span><strong>{data.auction_code} · {data.auction_title}</strong></li>
          <li><span>Deliver to</span><strong>{data.terms.deliver_to}</strong></li><li><span>Delivery</span><strong>{data.terms.delivery}{data.terms.delivery_terms ? ` · ${data.terms.delivery_terms}` : ""}</strong></li>
          <li><span>Payment terms</span><strong>{data.terms.payment}</strong></li>{data.terms.warranty && <li><span>Warranty</span><strong>{data.terms.warranty}</strong></li>}
          <li><span>Total excl. GST</span><strong>{inr2(data.subtotal)}</strong></li><li><span>GST</span><strong>{inr2(data.tax)}</strong></li><li><span>Total</span><strong>{inr2(data.total)}</strong></li>
          {data.status === "sent" && data.respond_by && <li><span>Respond by</span><strong className={`bn-sla is-${due.tone}`}>{formatDateTime(data.respond_by)}</strong></li>}</ul>
        <div className="bn-scroll"><table className="bn-table"><thead><tr><th>Item</th><th className="num">Qty</th><th className="num">Unit</th><th className="num">GST</th><th className="num">Total</th></tr></thead>
          <tbody>{data.lines.map(l => <tr key={l.source_line_id ?? l.line_id}><td>{l.item}{l.extra && <small className="bn-sla is-soon"> Additional item (not in the auction) · {QUOTE_STATE[l.quote_state ?? "draft"]}</small>}{l.extra && l.description && <><br/><small className="bn-muted">{l.description}</small></>}
              {!l.extra && l.bid_quantity && num(l.bid_quantity) !== num(l.quantity) && <><br/><small className="bn-muted">Bid quantity {num(l.bid_quantity).toLocaleString("en-IN")}; your bid price is unchanged</small></>}</td>
            <td className="num">{num(l.quantity).toLocaleString("en-IN")} {l.uom}</td><td className="num">{l.extra && l.quote_state !== "accepted" && l.quote_state !== "quoted" ? (l.target_price ? `target ${inr2(l.target_price)}` : "—") : inr2(l.unit_price)}</td><td className="num">{num(l.tax_rate)}%</td><td className="num">{l.extra && l.quote_state !== "accepted" ? "—" : inr2(l.net_amount ?? num(l.quantity) * num(l.unit_price))}</td></tr>)}</tbody></table></div>
        {!!extras.length && <p className="bn-muted">{extras.length} additional item{extras.length > 1 ? "s" : ""} worth {inr2(data.extra_value)} were added by the buyer to the awarded items ({inr2(data.awarded_value)}).</p>}
        {data.terms.scope && <><h3 className="bn-muted">Scope of supply</h3><p style={{whiteSpace: "pre-wrap"}}>{data.terms.scope}</p></>}
        {data.terms.conditions && <><h3 className="bn-muted">Terms and conditions</h3><p style={{whiteSpace: "pre-wrap"}}>{data.terms.conditions}</p></>}
        {data.terms.bid_commitment && <p className="bn-sla is-soon"><strong>Binding bid.</strong> {data.terms.bid_commitment}</p>}
        <p className="bn-muted"><Printer aria-hidden="true" style={{width: 14}}/> <button type="button" className="button-text" onClick={() => window.print()}>Print this page</button> for your records. Document fingerprint (SHA-256): <code style={{wordBreak: "break-all"}}>{data.document_sha256}</code></p>
      </section>
      {data.status === "extras_quote" ? <QuoteExtras key={data.version} data={data} onDone={setData} onError={setError}/>
        : data.status === "extras_quoted" ? <section className="bn-card"><h2><CheckCircle2 aria-hidden="true"/>Quote sent</h2><p className="bn-note" role="status">The buyer is reviewing your quote. You will get the contract to sign once it is approved.</p>
          <ul className="bn-list">{data.history.map((h, i) => <li key={i}><span>{h.text}</span><small>{formatDateTime(h.at)}</small></li>)}</ul></section>
        : <Respond key={data.version} data={data} onDone={setData} onError={setError}/>}
    </div>
  </BidnetPage>;
}

function QuoteExtras({data, onDone, onError}: {data: SupplierContract; onDone: (d: SupplierContract) => void; onError: (e: unknown) => void}) {
  const asked = data.lines.filter(l => l.extra && l.quote_state === "requested");
  const [answers, setAnswers] = useState<Record<string, {decision: "quote" | "decline"; unit_price: string; note: string}>>(
    Object.fromEntries(asked.map(l => [l.line_id ?? "", {decision: "quote" as const, unit_price: l.target_price ?? "", note: ""}])));
  const [busy, setBusy] = useState(false);
  const ready = asked.every(l => { const a = answers[l.line_id ?? ""]; return a.decision === "decline" || num(a.unit_price) > 0; });
  async function send() {
    setBusy(true); onError(null);
    try { onDone(await api.request<SupplierContract>(`/supplier/bidnet/contracts/${data.id}/quote`, "POST", {version: data.version,
      lines: asked.map(l => { const a = answers[l.line_id ?? ""]; return {line_id: l.line_id, decision: a.decision, unit_price: a.decision === "quote" ? a.unit_price : null, note: a.note}; })})); }
    catch (e) { onError(e); } finally { setBusy(false); }
  }
  const due = deadline(data.respond_by);
  return <section className="bn-card" aria-labelledby="sq-h"><h2 id="sq-h"><ClipboardCheck aria-hidden="true"/>Your quote for extra items</h2>
    {data.respond_by && <p>Quote by <strong className={`bn-sla is-${due.tone}`}>{formatDateTime(data.respond_by)}</strong>.</p>}
    {asked.map(l => { const a = answers[l.line_id ?? ""]; const set = (patch: Partial<typeof a>) => setAnswers({...answers, [l.line_id ?? ""]: {...a, ...patch}}); return <div key={l.line_id} className="bn-form">
      <p className="is-wide" style={{margin: 0}}><strong>{l.item}</strong> · {num(l.quantity).toLocaleString("en-IN")} {l.uom} · GST {num(l.tax_rate)}%{l.target_price ? ` · buyer's target ${inr2(l.target_price)}` : ""}{l.description ? ` · ${l.description}` : ""}</p>
      <label>Answer<select value={a.decision} onChange={e => set({decision: e.target.value as "quote" | "decline"})}><option value="quote">Quote a price</option><option value="decline">Decline this item</option></select></label>
      {a.decision === "quote" && <label>Unit price (₹, excl. GST)<input type="number" min={0} step="0.01" value={a.unit_price} onChange={e => set({unit_price: e.target.value})}/></label>}
      <label className="is-wide">Note to the buyer (optional)<input maxLength={500} value={a.note} onChange={e => set({note: e.target.value})} placeholder="e.g. delivered with the main order"/></label></div>; })}
    <div className="bn-actions"><Button disabled={busy || !ready} onClick={send}>Send quote</Button></div>
    <p className="bn-muted">Quoted prices are added to the contract only if the buyer accepts them. Declined items are removed.</p>
  </section>;
}

function Respond({data, onDone, onError}: {data: SupplierContract; onDone: (d: SupplierContract) => void; onError: (e: unknown) => void}) {
  const [answer, setAnswer] = useState<"accept" | "reject" | "">("");
  const [comments, setComments] = useState("");
  const [signer, setSigner] = useState({name: "", title: "", authorised: false});
  const [code, setCode] = useState("");
  const [sent, setSent] = useState<{sent_to: string; channel?: string; expires_in_minutes: number; dev_code?: string} | null>(null);
  const [channel, setChannel] = useState<"email" | "sms">("email");
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const named = signer.name.trim().length >= 3 && signer.title.trim().length >= 2;
  const ready = named && (answer === "accept" ? signer.authorised && /^\d{6}$/.test(code) : answer === "reject" ? comments.trim().length >= 10 : false);
  async function ask() {
    setBusy(true);
    const form = new FormData(); form.append("channel", channel);
    try { setSent(await api.request(`/supplier/bidnet/contracts/${data.id}/sign-code`, "POST", form)); } catch (e) { onError(e); } finally { setBusy(false); }
  }
  async function send() {
    setBusy(true); onError(null);
    const form = new FormData();
    Object.entries({decision: answer, version: String(data.version), comments, signer_name: signer.name, signer_title: signer.title, authorised: String(signer.authorised), code}).forEach(([k, v]) => form.append(k, v));
    files.forEach(f => form.append("files", f));
    try { onDone(await api.request<SupplierContract>(`/supplier/bidnet/contracts/${data.id}/respond`, "POST", form)); } catch (e) { onError(e); } finally { setBusy(false); }
  }
  const s = data.signature;
  return <section className="bn-card" aria-labelledby="sa-r"><h2 id="sa-r"><CheckCircle2 aria-hidden="true"/>Your response</h2>
    {data.status !== "sent" ? <>
      <p className={data.status === "accepted" ? "bn-note" : "bn-sla is-soon"} role="status">{data.status === "accepted" ? "You accepted this contract. The buyer has been told."
        : data.status === "not_accepted" ? "Not accepted: the contract was rejected or the response deadline passed. The award was withdrawn and this is recorded against your company as a deviation from the binding bid."
        : data.status === "cancelled" ? "The buyer withdrew this award. The contract and its purchase order are cancelled."
        : "You rejected this contract. The buyer has been told."}</p>
      {s && <ul className="bn-list"><li><span>Signed by</span><strong>{s.name} · {s.title}</strong></li><li><span>When</span><strong>{formatDateTime(s.at)}</strong></li>
        <li><span>Method</span><strong>One-time code sent by {s.method === "sms_otp" ? "SMS" : "email"} to {s.sent_to ?? s.email}</strong></li><li><span>Version signed</span><strong>{s.version_number}</strong></li>
        <li><span>Fingerprint</span><code style={{wordBreak: "break-all"}}>{s.document_sha256}</code></li></ul>}
      {data.signed_copy && <p><a href={`/api/supplier/bidnet/contracts/${data.id}/signed`}>Signed copy: {data.signed_copy.filename}</a></p>}</> : <>
      <div className="bn-actions" role="radiogroup" aria-label="Accept or reject">
        <label><input type="radio" name="po-answer" checked={answer === "accept"} onChange={() => setAnswer("accept")}/> Accept and sign</label>
        <label><input type="radio" name="po-answer" checked={answer === "reject"} onChange={() => setAnswer("reject")}/> Reject</label></div>
      {answer && <div className="bn-form">
        <label>Your full name<input value={signer.name} maxLength={150} autoComplete="name" onChange={e => setSigner({...signer, name: e.target.value})}/></label>
        <label>Designation<input value={signer.title} maxLength={120} placeholder="e.g. Director, Sales head" onChange={e => setSigner({...signer, title: e.target.value})}/></label>
        <label className="is-wide">Comments / exceptions{answer === "reject" ? " (required, at least 10 characters)" : ""}<textarea value={comments} onChange={e => setComments(e.target.value)} placeholder="e.g. delivery in two lots"/></label>
        <label className="is-wide"><Paperclip aria-hidden="true" style={{width: 14}}/> Supporting files (optional, up to 5)<input type="file" multiple onChange={e => setFiles(Array.from(e.target.files ?? []).slice(0, 5))}/></label></div>}
      {answer === "accept" && <>
        <label style={{display: "flex", gap: 8, alignItems: "flex-start"}}><input type="checkbox" style={{width: "auto"}} checked={signer.authorised} onChange={e => setSigner({...signer, authorised: e.target.checked})}/>
          <span>I am authorised to sign this {(DOC_TYPES[data.terms.doc_type ?? "contract"] ?? "contract").toLowerCase()} on behalf of {data.terms.parties?.supplier.name ?? "my company"}, and I accept version {data.number} as shown.</span></label>
        {data.sms_ready && <div className="bn-actions" role="radiogroup" aria-label="Where to send the code">
          <label><input type="radio" name="sign-channel" checked={channel === "email"} onChange={() => setChannel("email")}/> Email to {data.signer_email}</label>
          <label><input type="radio" name="sign-channel" checked={channel === "sms"} disabled={!data.signer_phone} onChange={() => setChannel("sms")}/> SMS to {data.signer_phone || "— (no mobile on file with the buyer)"}</label></div>}
        <div className="bn-actions"><Button variant="secondary" icon={KeyRound} disabled={busy} onClick={ask}>{sent ? "Send a new code" : channel === "sms" ? "Text me a signing code" : "Email me a signing code"}</Button>
          {sent && <span className="bn-muted">Code sent to {sent.sent_to}; valid for {sent.expires_in_minutes} minutes.</span>}</div>
        {sent?.dev_code && <p className="bn-sla is-soon" role="note">{sent.channel === "sms" ? "SMS" : "Email"} is not set up on this test system, so the code is shown here: <strong>{sent.dev_code}</strong>. On the live system it only goes by {sent.channel === "sms" ? "SMS" : "email"}.</p>}
        <label className="bn-muted">One-time code<input inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={e => setCode(e.target.value.replace(/\D/g, ""))} style={{width: 120, marginLeft: 8}}/></label></>}
      {answer && <div className="bn-actions"><Button icon={FileSignature} disabled={busy || !ready} onClick={send}>{answer === "accept" ? "Sign and accept" : "Reject contract"}</Button></div>}
      <p className="bn-muted">Your name, designation, the time, your network address and the document fingerprint are recorded with your answer.</p></>}
    {!!data.attachments.length && <p className="bn-muted"><Paperclip aria-hidden="true" style={{width: 13}}/> {data.attachments.map((f, i) => <span key={f.id}>{i ? ", " : ""}<a href={`/api/supplier/bidnet/contracts/${data.id}/attachments/${f.id}`}>{f.filename}</a></span>)}</p>}
    <h3 className="bn-muted" style={{display: "flex", gap: 6, alignItems: "center"}}><History aria-hidden="true" style={{width: 16}}/>Response history</h3>
    <ul className="bn-list">{data.history.map((h, i) => <li key={i}><span>{h.text}</span><small>{formatDateTime(h.at)}</small></li>)}</ul>
  </section>;
}
