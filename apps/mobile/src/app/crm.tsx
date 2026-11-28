import {NativeBusinessDiscovery} from '../components/business-discovery';
import { useCallback, useEffect, useState } from "react";
import { ScrollView, Text, TextInput, View } from "react-native";
import { Redirect, router } from "expo-router";
import { type CRMDashboard, type CRMFieldState, type CRMRecord, type Page, type ResourceDefinition } from "@nexahoreca/api-client";
import { api, useSession } from "../session";
import { Button, styles } from "../components/ui";
import { CRMChoice, CRMFields, initialCRMValues } from "../components/crm-fields";
import { MobileFieldDay, ReceiptCamera, ReceiptReview } from "../components/crm-field-day";

import { crmError } from "../crm-utils";
import * as Crypto from "expo-crypto";
export default function CRMScreen() {
  const { user, loading } = useSession();
  if (!loading && !user) return <Redirect href="/login" />;
  if (!user) return <Text>Opening CRM…</Text>;
  if (!user.permissions.includes("crm.view")) return <View style={styles.content}><Text style={styles.error}>CRM access is not assigned to your role.</Text></View>;
  return <CRMContent key={`${user.company_id}:${user.id}`} />;
}
function CRMContent() {
  const { user } = useSession();
  const [section, setSection] = useState("field"); const [catalog, setCatalog] = useState<ResourceDefinition[]>([]);
  const [state, setState] = useState<CRMFieldState | null>(null); const [dashboard, setDashboard] = useState<CRMDashboard | null>(null);
  const [rows, setRows] = useState<Page<CRMRecord> | null>(null); const [record, setRecord] = useState<CRMRecord | null>(null);
  const [values, setValues] = useState<Record<string, unknown>>({}); const [editing, setEditing] = useState(false);
  const [error, setError] = useState(""); const [message, setMessage] = useState(""); const [busy, setBusy] = useState(false); const [page, setPage] = useState(1);
  const [search, setSearch] = useState(""); const [query, setQuery] = useState(""); const [onlyToday, setOnlyToday] = useState(false);
  const [conversion, setConversion] = useState<string | null>(null); const [decisionNote, setDecisionNote] = useState<Record<string, unknown>>({ note: "" });
  const definition = catalog.find((r) => r.key === section);
  const write = user?.permissions.includes("crm.write");
  const reload = useCallback(async () => { setState(await api.crmFieldState()); }, []);
  useEffect(() => { void api.crmCatalog().then(setCatalog).catch((e) => setError(crmError(e))); void api.crmFieldState().then(setState).catch((e) => setError(crmError(e))); }, []);
  useEffect(() => { let active = true;
    const request = section === "dashboard" ? api.crmDashboard().then((d) => { if (active) setDashboard(d); }) : definition ? api.crmList(section, new URLSearchParams({ page: String(page), q: query, ...(onlyToday && state?.today ? { work_date: state.today } : {}) }).toString()).then((d) => { if (active) setRows(d); }) : Promise.resolve();
    void request.catch((e) => { if (active) setError(crmError(e)); }); return () => { active = false; };
  }, [section, definition, page, query, onlyToday, state?.today]);
  function navigate(key: string) { setSection(key); setEditing(false); setRecord(null); setRows(null); setPage(1); setMessage(""); setError(""); setConversion(null); setSearch(""); setQuery(""); setOnlyToday(false); }
  function create(key = section, initial: Record<string, unknown> = {}) {
    const schema = catalog.find((r) => r.key === key)?.schema; if (!schema) return;
    navigate(key); setValues({ ...initialCRMValues(schema, state?.today || new Date().toISOString().slice(0,10)), ...initial }); setEditing(true);
  }
  async function open(id: string) { setBusy(true); setError(""); try { const r = await api.crmGet(section, id); setRecord(r); setValues(r.values); setEditing(true); } catch (e) { setError(crmError(e)); } finally { setBusy(false); } }
  async function save() {
    if (!definition) return; setBusy(true); setError("");
    try { const allowed = Object.keys(definition.schema.properties || {}); const r = await api.crmSave(section, Object.fromEntries(Object.entries(values).filter(([key]) => allowed.includes(key))), record?.id); setRecord(r); setValues(r.values); setMessage("CRM record saved."); }
    catch (e) { setError(crmError(e)); } finally { setBusy(false); }
  }
  async function decision(action: "submit" | "approve" | "reject") {
    if (!record) return; setBusy(true); setError("");
    try { const r = await api.crmDecision(record.id, { command_id: Crypto.randomUUID(), version: Number(record.values.version), action, note: String(decisionNote.note || "") }); setRecord(r); setValues(r.values); setMessage(`Expense ${r.facts.status}.`); }
    catch (e) { setError(crmError(e)); } finally { setBusy(false); }
  }
  const canEdit = definition?.can_manage && !(section === "prospects" && record?.facts.status === "converted") && !(section === "expenses" && record && !["draft", "rejected"].includes(String(record.facts.status)));
  return <ScrollView style={styles.screen} contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled"><Text style={styles.eyebrow}>CRM & FIELD SALES</Text><Text style={styles.title}>{definition?.title || (section === "field" ? "My field day" : "CRM overview")}</Text><Button title="Workspace home" secondary onPress={() => router.replace("/")} disabled={busy} /><ScrollView horizontal contentContainerStyle={{ gap: 8 }} showsHorizontalScrollIndicator>{[["field", "My field day"], ["discovery","Discover nearby businesses"], ["dashboard", "Overview"], ...catalog.map((r) => [r.key, r.title])].map(([key, name]) => <Button key={key} title={name} secondary={section !== key} disabled={busy} onPress={() => navigate(key)} />)}</ScrollView>{error ? <Text accessibilityRole="alert" style={styles.error}>{error}</Text> : null}{message ? <Text style={styles.subtitle}>{message}</Text> : null}
    {section === "discovery" && <NativeBusinessDiscovery/>}{section === "field" && <MobileFieldDay state={state} reload={reload} canWrite={!!write} />}
    {section === "dashboard" && dashboard && <><View style={styles.card}><Text style={styles.heading}>This month · {dashboard.starts_on} – {dashboard.ends_on}</Text><Text>Prospects: {dashboard.prospects_added} · Visits: {dashboard.completed_visits} · New accounts: {dashboard.new_accounts}</Text><Text>Current pipeline: {dashboard.currency} {dashboard.pipeline_value}</Text><Text style={styles.subtitle}>{dashboard.financial_actuals_status}</Text></View>{dashboard.performance.map((r) => <View key={r.executive_id} style={styles.card}><Text style={styles.heading}>{r.name}</Text><Text>Visits {r.visits} · Accounts {r.new_accounts} · Pipeline {r.pipeline_value}</Text></View>)}</>}
    {definition && (editing ? <><View style={styles.card}><Text style={styles.heading}>{record ? "CRM record" : "New CRM record"}</Text><CRMFields schema={definition.schema} values={values} onChange={setValues} disabled={!canEdit || busy} />{canEdit && <Button title={busy ? "Saving…" : "Save CRM record"} disabled={busy} onPress={() => void save()} />}<Button title="Back to list" secondary disabled={busy} onPress={() => { navigate(section); void api.crmList(section).then(setRows).catch((e) => setError(crmError(e))); }} />{record && <Button title="Reload record" secondary disabled={busy} onPress={() => void open(record.id)} />}</View>{record && <View style={styles.card}><Text style={styles.heading}>Activity details</Text>{Object.entries(record.facts).filter(([key]) => !key.endsWith("_id")).map(([key, value]) => <Text key={key} style={styles.subtitle}>{key.replaceAll("_", " ")}: {value == null ? "—" : key === "decision_by" ? record.labels.decision_by || "—" : typeof value === "object" ? JSON.stringify(value) : String(value)}</Text>)}{section === "prospects" && record.facts.status !== "converted" && write && <><Button title="Plan visit / follow-up" onPress={() => create("work-plans", { prospect_id: record.id, executive_id: record.values.executive_id })} /><Button title="Create opportunity" onPress={() => create("opportunities", { prospect_id: record.id, executive_id: record.values.executive_id })} /><Button title="Record sample" onPress={() => create("samples", { prospect_id: record.id, executive_id: record.values.executive_id })} /><CRMChoice resource="crm-customers" label="Link converted customer" value={conversion} onChange={setConversion} disabled={busy} /><Button title="Confirm customer conversion" disabled={busy || !conversion} onPress={() => { setBusy(true); void api.crmConvert(record.id, { command_id: Crypto.randomUUID(), version: Number(record.values.version), customer_id: conversion! }).then((r) => { setRecord(r); setValues(r.values); }).catch((e) => setError(crmError(e))).finally(() => setBusy(false)); }} /></>}
    {section === "opportunities" && record.values.customer_id != null && user?.permissions.includes("sales.write") && <><Button title="Prepare quotation" onPress={() => router.push({ pathname: "/sales", params: { customer_id: String(record.values.customer_id), opportunity_id: record.id } })} /><Button title="Prepare CRM order" onPress={() => router.push({ pathname: "/sales", params: { kind: "orders", customer_id: String(record.values.customer_id), opportunity_id: record.id } })} /></>}
    {section === "expenses" && <><ReceiptReview expense={record} />{write && record.values.executive_id === user?.id && ["draft", "rejected"].includes(String(record.facts.status)) && <><ReceiptCamera expense={record} onChange={(r) => { setRecord(r); setValues(r.values); }} /><Button title="Submit expense" disabled={busy} onPress={() => void decision("submit")} /></>}{user?.permissions.includes("crm.expenses.approve") && record.values.executive_id !== user.id && record.facts.status === "submitted" && <><CRMFields schema={{ properties: { note: { type: "string", maxLength: 2000 } } }} values={decisionNote} onChange={setDecisionNote} disabled={busy} /><Button title="Approve expense" disabled={busy} onPress={() => void decision("approve")} /><Button title="Reject expense" disabled={busy} secondary onPress={() => void decision("reject")} /></>}</>}
    </View>}</> : <><TextInput style={styles.input} accessibilityLabel="Search CRM records" placeholder="Search CRM records" value={search} onChangeText={setSearch} /><Button title="Search records" secondary disabled={busy} onPress={() => { setQuery(search); setPage(1); }} />{["work-plans", "attendance"].includes(section) && <Button title={onlyToday ? "Show all dates" : "Show today only"} secondary onPress={() => { setOnlyToday(!onlyToday); setPage(1); }} />}<Button title="Refresh records" secondary disabled={busy} onPress={() => { void api.crmList(section, new URLSearchParams({ page: String(page), q: query, ...(onlyToday && state?.today ? { work_date: state.today } : {}) }).toString()).then(setRows).catch((e) => setError(crmError(e))); }} />{definition.can_manage && <Button title="Add CRM record" onPress={() => create()} />}{rows?.items.map((r) => <View style={styles.card} key={r.id}><Text style={styles.heading}>{String(r.values.name || r.values.title || r.values.description || r.labels.customer_id || r.labels.prospect_id || r.facts.work_date || section)}</Text><Text style={styles.subtitle}>{r.labels.executive_id} · {String(r.facts.status || r.values.stage || r.values.status || r.facts.outcome || "")}</Text>{r.values.work_date != null && <Text>{String(r.values.work_date)} · #{String(r.values.route_sequence)}</Text>}<Button title="Open record" secondary disabled={busy} onPress={() => void open(r.id)} /></View>)}{rows?.items.length === 0 && <Text>No records yet.</Text>}<View style={styles.row}><Button title="Previous" secondary disabled={page === 1} onPress={() => setPage(page-1)} /><Text>Page {page}</Text><Button title="Next" secondary disabled={!rows || page*25 >= rows.total} onPress={() => setPage(page+1)} /></View></>)}
  </ScrollView>;
}






