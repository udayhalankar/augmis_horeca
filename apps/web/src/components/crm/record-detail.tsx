"use client";
import {readable} from '@/lib/format';
import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import type { Attachment, CRMRecord, Schema } from "@nexahoreca/api-client";
import { api } from "@/lib/api";
import { useSession } from "@/components/session-provider";
import { ErrorMessage } from "@/components/masters/master-workspace";
import { SchemaFields, title } from "@/components/masters/schema-form";
import { reference } from "./management";
function text(value: unknown) { return value == null || value === "" ? "—" : typeof value === "object" ? readable(value) : String(value); }

export function RecordDetail({ section, record, manager, canWrite, onChange, onCreate, onRemoved }: { section: string; record: CRMRecord; manager: boolean; canWrite: boolean; onChange: (record: CRMRecord) => void; onCreate: (section: string) => void; onRemoved: () => void }) {
  const { user } = useSession();
  const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false);
  const [actionValues, setActionValues] = useState<Record<string, unknown>>({}); const [action, setAction] = useState("");
  const [files, setFiles] = useState<Attachment[]>([]);
  useEffect(() => { if (section === "expenses") void api.crmFiles(record.id).then(setFiles).catch(setError); }, [section, record.id]);
  async function execute(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError(null);
    try {
      let result: CRMRecord;
      const data = { ...actionValues, version: Number(record.values.version), command_id: crypto.randomUUID() };
      if (action === "convert") result = await api.crmConvert(record.id, { version: data.version, command_id: data.command_id, customer_id: String(actionValues.customer_id || "") });
      else if (action === "reassign") result = await api.request<CRMRecord>(`/crm/prospects/${record.id}/reassign`, "POST", { ...actionValues, version: data.version });
      else result = await api.crmDecision(record.id, { version: data.version, command_id: data.command_id, action: action as "submit" | "approve" | "reject", note: String(actionValues.note || "") });
      onChange(result); setAction("");
    } catch (e) { setError(e); } finally { setBusy(false); }
  }
  let schema: Schema = { type: "object", properties: { note: { type: "string", maxLength: 2000 } } };
  if (action === "convert") schema = { type: "object", required: ["customer_id"], properties: { customer_id: reference("crm-customers", "Canonical customer") } };
  if (action === "reassign") schema = { type: "object", required: ["executive_id", "reason"], properties: { executive_id: reference("crm-executives", "New executive"), territory_id: reference("territories", "New territory"), reason: { type: "string", minLength: 1, maxLength: 1000 } } };
  return <section className="panel crm-detail"><h2>Activity details</h2><ErrorMessage error={error} /><dl className="crm-facts">{Object.entries(record.facts).filter(([key]) => !key.endsWith("_id")).map(([key, value]) => <div key={key}><dt>{title(key)}</dt><dd>{key === "score_breakdown" ? Object.entries(value as Record<string, unknown>).map(([k,v]) => `${title(k)}: ${v}`).join(" · ") : key === "decision_by" ? record.labels.decision_by || "—" : text(value)}</dd></div>)}</dl>
    {section === "opportunities" && record.values.customer_id != null && user?.permissions.includes("sales.write") && <div className="form-actions"><Link className="button-primary" href={`/sales?customer_id=${encodeURIComponent(String(record.values.customer_id))}&opportunity_id=${record.id}`}>Prepare quotation</Link><Link className="button-secondary" href={`/sales?kind=orders&customer_id=${encodeURIComponent(String(record.values.customer_id))}&opportunity_id=${record.id}`}>Prepare CRM order</Link></div>}
    {section === "allocations" && manager && <button className="button-secondary" disabled={busy} onClick={() => { setBusy(true); void api.request(`/crm/allocations/${record.id}?version=${record.values.version}`, "DELETE").then(onRemoved).catch(setError).finally(() => setBusy(false)); }}>Remove territory allocation</button>}
    {section === "targets" && <div className="crm-target-progress">{[["Visits", record.facts.visits_achieved, record.values.visit_target], ["New accounts", record.facts.new_accounts_achieved, record.values.new_account_target]].map(([label, actual, target]) => <label key={String(label)}>{text(label)} · {text(actual)} / {text(target)}<progress max={Number(target) || 1} value={Number(actual) || 0} /></label>)}</div>}
    {section === "prospects" && record.facts.status !== "converted" && canWrite && <div className="form-actions"><button className="button-secondary" onClick={() => onCreate("work-plans")}>Plan visit / follow-up</button><button className="button-secondary" onClick={() => onCreate("opportunities")}>Create opportunity</button><button className="button-secondary" onClick={() => onCreate("samples")}>Record sample</button><button onClick={() => { setAction("convert"); setActionValues({}); }}>Link converted customer</button>{manager && <button className="button-secondary" onClick={() => { setAction("reassign"); setActionValues({ territory_id: record.values.territory_id || null }); }}>Reassign prospect</button>}</div>}
    {section === "expenses" && <><h3>Receipts</h3>{files.map((file) => <p key={file.id}><a href={`/api/crm/expenses/${record.id}/files/${file.id}`}>{file.filename}</a> · {file.size_bytes} bytes</p>)}{canWrite && record.values.executive_id === user?.id && ["draft", "rejected"].includes(String(record.facts.status)) && <label>Attach receipt<input type="file" accept=".pdf,.jpg,.jpeg,.png,.webp" disabled={busy} onChange={(e) => { const file = e.target.files?.[0]; if (!file) return; const body = new FormData(); body.append("file", file); setBusy(true); void api.crmUploadReceipt(record.id, body).then(() => api.crmGet("expenses", record.id)).then(onChange).catch(setError).finally(() => setBusy(false)); }} /></label>}<div className="form-actions">{canWrite && record.values.executive_id === user?.id && ["draft", "rejected"].includes(String(record.facts.status)) && <button onClick={() => { setAction("submit"); setActionValues({}); }}>Submit expense</button>}{user?.permissions.includes("crm.expenses.approve") && record.values.executive_id !== user.id && record.facts.status === "submitted" && <><button onClick={() => { setAction("approve"); setActionValues({}); }}>Approve expense</button><button className="button-secondary" onClick={() => { setAction("reject"); setActionValues({}); }}>Reject expense</button></>}</div></>}
    {action && <form className="master-form crm-action-form" onSubmit={(e) => void execute(e)}><h3>{title(action)}</h3>{action === "convert" && <p>Create the customer in <Link href="/masters/customers" target="_blank">Customer Master</Link>, then select the same assigned executive’s account here.</p>}<SchemaFields schema={schema} value={actionValues} onChange={setActionValues} disabled={busy} /><div className="form-actions"><button type="submit" disabled={busy}>Confirm {action}</button><button type="button" className="button-secondary" onClick={() => setAction("")}>Cancel</button></div></form>}
  </section>;
}



