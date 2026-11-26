import { useEffect, useRef, useState } from "react";
import { router } from 'expo-router';
import { Text, TextInput, View } from "react-native";
import * as Crypto from "expo-crypto";
import type { QuoteRevisionSummary, SalesDocument } from "@nexahoreca/api-client";
import { createCommandIssuer } from "@nexahoreca/shared";
import { api, useSession } from "../session";
import { crmError } from "../crm-utils";
import { Button, styles } from "./ui";
export function MobileSalesDocument({ kind, record, historical, onChange, onRevision, onEdit, onReload, onBack }: { kind: "quotations" | "orders"; record: SalesDocument; historical: boolean; onChange: (r: SalesDocument) => void; onRevision: (r: SalesDocument) => void; onEdit: () => void; onReload: () => void; onBack: () => void }) {
  const { user } = useSession(); const permissions = user?.permissions || []; const can = (p: string) => permissions.includes(p);
  const [revisions, setRevisions] = useState<QuoteRevisionSummary[]>([]); const [action, setAction] = useState(""); const [note, setNote] = useState(""); const [reference, setReference] = useState(""); const [attested, setAttested] = useState(false); const [busy, setBusy] = useState(false); const [error, setError] = useState("");
  const issuer = useRef(createCommandIssuer(Crypto.randomUUID)); const order = "commercial_status" in record ? record : null; const quote = "current_revision" in record ? record : null;
  const own = record.created_by === user?.id || record.executive_id === user?.id; const snapshot = record.snapshot;
  useEffect(() => { if (kind === "quotations") void api.salesRevisions(record.id).then(setRevisions).catch((e) => setError(crmError(e))); }, [kind, record.id, record.version]);
  function choose(value: string) { setAction(value); setNote(""); setReference(""); setAttested(false); setError(""); }
  async function run() {
    setBusy(true); setError("");
    try { let path = action; let body: Record<string, unknown> = { version: record.version, note };
      if (["approve", "reject"].includes(action)) { path = "review"; body.decision = action; }
      if (action === "repeat") body = { delivery_date: null };
      if (action === "cancel" && order) body.release_reference = reference;
      if (action.startsWith("handoff:")) { path = "handoff"; body = { ...body, to_status: action.split(":")[1], evidence_reference: reference, physical_action_completed: attested, lines: record.lines.map((line) => ({ order_line_id: line.id, quantity: line.quantity })) }; }
      const result = await api.salesAction(kind, record.id, path, { ...body, command_id: issuer.current.issue(`${kind}/${record.id}/${path}`, body) }); issuer.current.acknowledge(); setAction(""); onChange(result);
    } catch (e) { setError(crmError(e)); } finally { setBusy(false); }
  }
  const actions: [string, string][] = [];
  if (!historical) {
    if (quote && can("sales.write") && ["draft", "rejected"].includes(quote.status)) actions.push(["submit", "Submit quotation"]);
    if (quote?.status === "pending_approval" && can("sales.approve") && !own) actions.push(["approve", "Approve quotation"], ["reject", "Reject quotation"]);
    if (quote?.status === "approved" && can("sales.confirm")) actions.push(["convert", "Convert to confirmed Sales Order"]);
    if (quote && can("sales.write") && !["converted", "cancelled"].includes(quote.status)) actions.push(["cancel", "Cancel quotation"]);
    if (order?.status === "draft") {
      if (can("sales.write") && !order.quotation_id && order.commercial_status !== "pending") actions.push(["submit", "Submit commercial review"]);
      if (order.commercial_status === "pending" && can("sales.approve") && !own) actions.push(["approve", "Approve terms"], ["reject", "Reject terms"]);
      if (can("sales.confirm")) actions.push(["confirm", "Confirm Sales Order"]);
    }
    if (order && ["confirmed", "credit_approved"].includes(order.status) && can("sales.confirm")) actions.push(["release-credit", "Check / release credit"]);
    if (order && ["confirmed", "credit_approved", "allocated", "picking", "packed"].includes(order.status) && order.current_credit?.hold && can("sales.credit.approve") && !own) actions.push(["approve-credit", "Approve credit exception"]);
    if (order?.allowed_next_status === 'delivered' && can('sales.deliver')) actions.push(['handoff:delivered','Record delivered']);
    if (order?.status === "delivered" && can("sales.close")) actions.push(["close", "Close reconciled order"]);
    if (order && !["draft", "cancelled"].includes(order.status) && can("sales.write")) actions.push(["repeat", "Create repeat draft"]);
    if (order && !["dispatched", "delivered", "closed", "cancelled"].includes(order.status) && can("sales.write") && (order.status === "draft" || can("sales.manage"))) actions.push(["cancel", "Cancel order"]);
  }
  const edit = can("sales.write") && !historical && (quote ? !["converted", "cancelled"].includes(quote.status) : order?.status === "draft" && !order.quotation_id);
  return <><View style={styles.card}><Text style={styles.heading}>{record.code}{quote ? ` · Revision ${quote.current_revision}` : ""}</Text><Text>{record.status.replaceAll("_", " ")}{historical ? " · Historical revision (read only)" : ""}</Text><Text>{record.customer_name} · {record.executive_name}</Text><Text>Payment: {snapshot.terms.name} · {snapshot.terms.days} days</Text><Text>Delivery: {snapshot.delivery.method} · {snapshot.delivery.requested_date || "Unscheduled"}</Text><Text>{Object.values(snapshot.delivery.address).filter(Boolean).join(", ")}</Text>{quote && <Text>Valid through {snapshot.valid_until}</Text>}{order && <Text>Source {order.source} · Commercial {order.commercial_status} · Credit {order.credit_status}</Text>}{record.lines.map((line) => <View key={line.id} style={{ gap: 5, borderTopWidth: 1, borderColor: "#dbe4ea", paddingTop: 12 }}><Text style={styles.label}>{line.pricing.product_name} · {line.pricing.product_code}</Text><Text>{line.pricing.quantity} {line.pricing.uom_code} × {line.pricing.final_unit_price}</Text><Text>Discount {line.pricing.discount_amount} ({line.pricing.discount_percent}%) · GST {line.pricing.tax_amount} ({line.pricing.tax_rate}%)</Text><Text>Total {line.pricing.line_total} · Margin {line.pricing.margin_percent ?? "Unknown"}%</Text>{line.pricing.steps.map((step, i) => <Text key={i} style={styles.subtitle}>{step.label} → {step.unit_price_after}</Text>)}</View>)}<Text>Items before tax {snapshot.pricing.net_amount} · Tax {snapshot.pricing.tax_amount}</Text><Text>Delivery {snapshot.delivery.charge} · Delivery tax {snapshot.delivery.tax_amount}</Text><Text style={styles.heading}>Total {snapshot.currency} {snapshot.total_amount}</Text>{snapshot.approval_reasons.map((r) => <Text key={r} style={styles.error}>{r.replaceAll("_", " ")}</Text>)}{record.values.notes ? <Text>{String(record.values.notes)}</Text> : null}
    {order && order.status !== "draft" && order.status !== "cancelled" && <Text style={styles.subtitle}>Confirmed demand: accepted quantities and prices are locked.</Text>}
    <Button title="Back to list" secondary disabled={busy} onPress={onBack} /><Button title="Reload current document" secondary disabled={busy} onPress={onReload} />{edit && <Button title={quote ? "Create new revision" : "Edit order draft"} disabled={busy} onPress={onEdit} />}
    {revisions.map((r) => <Button key={r.id} title={`View revision ${r.revision_number} · ${r.total_amount}`} secondary disabled={busy} onPress={() => { setBusy(true); void api.salesRevision(record.id, r.revision_number).then(onRevision).catch((e) => setError(crmError(e))).finally(() => setBusy(false)); }} />)}</View>
    {order?.current_credit && <View style={styles.card}><Text style={styles.heading}>Live credit check</Text><Text>{order.current_credit.hold ? order.credit_override_valid ? "Finance exception active" : "CREDIT HOLD" : "Clear"}</Text>{Object.entries(order.current_credit).filter(([key]) => !["customer_id", "fingerprint", "reasons", "hold"].includes(key)).map(([key, value]) => <Text key={key}>{key.replaceAll("_", " ")}: {value ?? "Unknown"}</Text>)}{order.current_credit.reasons.map((r) => <Text key={r} style={styles.error}>{r.replaceAll("_", " ")}</Text>)}<Text style={styles.subtitle}>Allocation and dispatch recheck credit. Exceptions last eight hours and expire when exposure changes.</Text></View>}
    <View style={styles.card}>{error ? <Text accessibilityRole="alert" style={styles.error}>{error}</Text> : null}{order && ["credit_approved","allocated","picking","packed"].includes(order.status) && can("wms.view") && <Button title="Open warehouse" onPress={() => router.push("/wms")} />}{actions.map(([key, label]) => <Button key={key} title={label} disabled={busy} onPress={() => choose(key)} />)}{action ? <><Text style={styles.heading}>{action.replaceAll(":", " ").replaceAll("_", " ")}</Text>{action === "convert" && <Text>This accepts the quotation as confirmed demand. Credit may still hold fulfilment.</Text>}{action.startsWith("handoff:") && <><Text>Record verified customer delivery for every dispatched order line.</Text><TextInput style={styles.input} accessibilityLabel="Evidence reference" placeholder="Evidence reference" value={reference} onChangeText={setReference} /><Button title={attested ? "✓ Physical action verified for all quantities" : "Attest physical action completed for all quantities"} secondary={!attested} onPress={() => setAttested(!attested)} /></>}{action === "cancel" && order && ["allocated", "picking", "packed"].includes(order.status) && <TextInput style={styles.input} accessibilityLabel="Warehouse release reference" placeholder="Warehouse release reference" value={reference} onChangeText={setReference} />}<TextInput accessibilityLabel="Decision note" style={styles.input} multiline placeholder="Decision / action note" maxLength={2000} value={note} onChangeText={setNote} /><Button title="Apply action" disabled={busy || (action.startsWith("handoff:") && (!attested || !reference.trim()))} onPress={() => void run()} /><Button title="Close action" secondary disabled={busy} onPress={() => setAction("")} /></> : null}</View>
    <View style={styles.card}><Text style={styles.heading}>Document history</Text>{record.history.map((e) => <View key={e.id}><Text style={styles.label}>{e.action.replaceAll(".", " ")}</Text><Text>{e.actor} · {e.created_at}</Text>{e.note ? <Text>{e.note}</Text> : null}{e.evidence_reference ? <Text>Evidence: {e.evidence_reference}</Text> : null}</View>)}</View></>;
}
