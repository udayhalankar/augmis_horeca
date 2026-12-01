"use client";
/* Approval request detail: decision header, key facts, structured business context, route and history. */
import Link from "next/link";
import {useState} from "react";
import {AlertTriangle, Check, CircleDot, Clock, ExternalLink, FileText, History, Route, ShieldAlert, Users} from "lucide-react";
import {approvalActionLabels, type ApprovalAction, type ApprovalRequest} from "@nexahoreca/api-client";
import {formatDate, formatDateTime, formatMoney, formatNumber, humanize} from "@/lib/format";
import "./approval-detail.css";

const label = (k: string) => humanize(k).replace(/^./, c => c.toUpperCase());
const MONEY = /(amount|total|value|exposure|outstanding|overdue|limit|credit|price|cost|balance|charge)/i;
const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;
const ISO_TIME = /^\d{4}-\d{2}-\d{2}T/;

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const empty = (v: unknown) => v === null || v === undefined || v === "" || (Array.isArray(v) && !v.length);
/** Internal identifiers and empty values are not shown to approvers. */
const shown = (o: Record<string, unknown>) => Object.entries(o).filter(([k, v]) => !(k === "id" || k.endsWith("_id") || k.endsWith("_ids") || (typeof v === "string" && UUID.test(v))) && !empty(v));
const parsed = (v: unknown) => { if (typeof v === "string" && /^\s*[[{]/.test(v)) { try { return JSON.parse(v) as unknown; } catch { return v; } } return v; };
const isRecord = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);

/** A list of records becomes a small table; a single record becomes a compact fact list. */
function Records({rows, currency}: {rows: Record<string, unknown>[]; currency: string}) {
  const cols = [...new Set(rows.flatMap(r => shown(r).map(([k]) => k)))];
  if (!cols.length) return <span className="apd-muted">—</span>;
  if (rows.length === 1) return <dl className="apd-mini">{shown(rows[0]).map(([k, v]) => <div key={k}><dt>{label(k)}</dt><dd><Value k={k} v={v} currency={currency}/></dd></div>)}</dl>;
  const num = (k: string) => rows.every(r => empty(r[k]) || /^-?\d+(\.\d+)?$/.test(String(r[k])));
  return <div className="apd-table-wrap"><table className="apd-table"><thead><tr>{cols.map(c => <th key={c} className={num(c) ? "is-num" : ""}>{label(c)}</th>)}</tr></thead>
    <tbody>{rows.map((r, i) => <tr key={i}>{cols.map(c => <td key={c} className={num(c) ? "is-num" : ""}><Value k={c} v={r[c]} currency={currency}/></td>)}</tr>)}</tbody></table></div>;
}

function Value({k, v: raw, currency}: {k: string; v: unknown; currency: string}) {
  const v = parsed(raw);
  if (empty(v)) return <span className="apd-muted">—</span>;
  if (Array.isArray(v) && v.every(isRecord)) return <Records rows={v as Record<string, unknown>[]} currency={currency}/>;
  if (isRecord(v)) return <Records rows={[v]} currency={currency}/>;
  if (typeof v === "boolean") return <span className={`apd-bool ${v ? (/hold|block|overdue|risk/i.test(k) ? "is-bad" : "is-yes") : "is-no"}`}>{v ? "Yes" : "No"}</span>;
  if (Array.isArray(v)) return <span className="apd-tags">{v.map((x, i) => <span key={i}>{humanize(x)}</span>)}</span>;
  const text = String(v);
  if (typeof v === "number" || /^-?\d+(\.\d+)?$/.test(text)) return <span className="apd-num">{MONEY.test(k) ? formatMoney(text, currency) : /percent/i.test(k) ? `${formatNumber(text)}%` : formatNumber(text)}</span>;
  if (ISO_TIME.test(text)) return <span>{formatDateTime(text)}</span>;
  if (ISO_DAY.test(text)) return <span>{formatDate(text)}</span>;
  return <span>{humanize(text)}</span>;
}

/** Scalars become a fact grid; each nested object becomes its own titled card. */
function Context({value, currency}: {value: unknown; currency: string}) {
  if (!isRecord(value)) return null;
  const entries = shown(value).map(([k, v]) => [k, parsed(v)] as [string, unknown]);
  const complex = (v: unknown) => isRecord(v) || (Array.isArray(v) && v.some(isRecord));
  const scalars = entries.filter(([, v]) => !complex(v));
  const groups = entries.filter(([, v]) => complex(v) && (isRecord(v) ? shown(v).length > 0 : true));
  return <>
    {scalars.length > 0 && <dl className="apd-facts">{scalars.map(([k, v]) => <div key={k}><dt>{label(k)}</dt><dd><Value k={k} v={v} currency={currency}/></dd></div>)}</dl>}
    {groups.map(([k, g]) => <section key={k} className="apd-group"><h4>{k.toLowerCase() === "credit" ? <ShieldAlert aria-hidden="true"/> : <FileText aria-hidden="true"/>}{label(k)}</h4>
      {isRecord(g) ? <dl className="apd-facts">{shown(g).map(([gk, gv]) => <div key={gk} className={Array.isArray(parsed(gv)) || isRecord(parsed(gv)) ? "is-wide" : ""}><dt>{label(gk)}</dt><dd><Value k={gk} v={gv} currency={currency}/></dd></div>)}</dl>
        : <Records rows={(g as unknown[]).filter(isRecord)} currency={currency}/>}</section>)}
  </>;
}

export function ApprovalDetail({detail, onAction}: {detail: ApprovalRequest; onAction: (a: ApprovalAction) => void}) {
  const [now] = useState(() => Date.now());
  const open = ["pending", "clarification"].includes(detail.status);
  const due = detail.due_at ? new Date(detail.due_at) : null;
  const overdue = open && due && due.getTime() < now;
  const currency = detail.context.currency || "INR";
  return <div className="apd">
    <header className="apd-head">
      <div className="apd-badges"><span className={`apd-status st-${detail.status}`}>{humanize(detail.status)}</span><span className="apd-type">{humanize(detail.approval_type)}</span>{overdue && <span className="apd-status st-overdue"><AlertTriangle aria-hidden="true"/>Overdue</span>}</div>
      <p className="apd-requester">Requested by <strong>{detail.requested_by}</strong></p>
    </header>

    <div className="apd-kpis">
      <div><small>Amount</small><strong>{formatMoney(detail.context.amount, currency)}</strong></div>
      <div><small>Percentage</small><strong>{formatNumber(detail.context.percentage)}%</strong></div>
      <div className={overdue ? "is-late" : ""}><small>Due</small><strong>{due ? formatDateTime(detail.due_at) : "—"}</strong></div>
      <div><small>Level</small><strong>{detail.level + 1} of {detail.steps.length}</strong></div>
    </div>

    <section className="apd-approvers"><h3><Users aria-hidden="true"/>Current approvers</h3>
      {detail.eligible_approvers?.length ? <div className="apd-people">{detail.eligible_approvers.map(p => <span key={p}><b aria-hidden="true">{p.split(/\s+/).map(w => w[0]).slice(0, 2).join("").toUpperCase()}</b>{p}</span>)}</div>
        : <p className="apd-warn">No eligible reviewer currently available; review role/maker-checker configuration.</p>}
    </section>

    {detail.actions.length > 0 && <div className="apd-decide"><span>Your decision</span>{detail.actions.map(a => <button key={a} type="button" className={a === "approve" ? "button-primary" : a === "reject" ? "button-secondary apd-reject" : "button-secondary"} onClick={() => onAction(a)}>{a === "approve" && <Check aria-hidden="true"/>}{approvalActionLabels[a]}</button>)}
      {detail.source_path && <Link className="apd-source" href={detail.source_path}><ExternalLink aria-hidden="true"/>Open source workspace</Link>}</div>}
    {!detail.actions.length && detail.source_path && <p><Link className="apd-source" href={detail.source_path}><ExternalLink aria-hidden="true"/>Open source workspace</Link></p>}

    <section className="apd-section"><h3><FileText aria-hidden="true"/>What is being approved</h3><Context value={detail.context.summary} currency={currency}/></section>

    <section className="apd-section"><h3><Route aria-hidden="true"/>Approval route</h3>
      <ol className="apd-route">{detail.steps.map((s, i) => { const state = i < detail.level || detail.status === "approved" ? "done" : i === detail.level && open ? "current" : ""; return <li key={i} className={state}>
        <span className="apd-dot">{state === "done" ? <Check aria-hidden="true"/> : state === "current" ? <CircleDot aria-hidden="true"/> : i + 1}</span>
        <div><strong>Level {i + 1}: {state === "current" ? "Current · " : ""}{s.role || "Authorized module approver"}</strong><small><Clock aria-hidden="true"/>{s.hours} hours{s.escalation_role ? ` · Escalate to ${s.escalation_role}` : ""}</small></div></li>; })}</ol>
    </section>

    <section className="apd-section"><h3><History aria-hidden="true"/>Approval history</h3>
      {detail.history?.length ? <ol className="apd-history">{detail.history.map(e => <li key={e.id}><strong>{humanize(e.action)} · {e.actor}</strong>{e.note && <p>{e.note}</p>}<small>{formatDateTime(e.created_at)}</small></li>)}</ol> : <p className="apd-muted">No decisions yet.</p>}
    </section>
  </div>;
}
