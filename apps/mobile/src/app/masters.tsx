import { useEffect, useState } from "react";
import { Redirect } from "expo-router";
import { ActivityIndicator, Pressable, ScrollView, Text, TextInput, View } from "react-native";
import type { MasterRecord, Page, ResourceDefinition } from "@nexahoreca/api-client";
import { api, useSession } from "../session";
import { Button, styles } from "../components/ui";

const label = (key: string) => key.replace(/_ids?$/, "").replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
function readable(value: unknown): string {
  if (value == null || value === "") return "—";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (Array.isArray(value)) return value.map(readable).join("\n\n") || "—";
  if (typeof value === "object") return Object.entries(value as Record<string, unknown>).filter(([k, v]) => !["id", "is_active"].includes(k) && v !== "" && v != null).map(([k, v]) => `${label(k)}: ${readable(v)}`).join("\n");
  return String(value);
}

export default function Masters() {
  const { user, loading } = useSession();
  const [catalog, setCatalog] = useState<ResourceDefinition[]>([]);
  const [resource, setResource] = useState<ResourceDefinition | null>(null);
  const [result, setResult] = useState<Page<MasterRecord> | null>(null);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [revision, setRevision] = useState(0);
  const [record, setRecord] = useState<MasterRecord | null>(null);
  const [references, setReferences] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!user) return;
    let active = true;
    void api.masterCatalog().then((data) => { if (active) setCatalog(data); }).catch((e: Error) => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [user, revision]);
  useEffect(() => {
    if (!user || !resource) return;
    let active = true;
    void api.masterList(resource.key, new URLSearchParams({ q: query, page: String(page) }).toString()).then((data) => { if (active) { setResult(data); setError(""); } }).catch((e: Error) => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [user, resource, page, query, revision]);
  async function open(item: MasterRecord) {
    if (!resource) return;
    setBusy(true); setError(""); setReferences({});
    try {
      const current = await api.masterGet(resource.key, item.id);
      const names: Record<string, string> = {};
      await Promise.all(Object.entries(resource.schema.properties || {}).filter(([, s]) => s.reference).map(async ([key, schema]) => {
        const value = current.values[key];
        if (!value) return;
        const ids = Array.isArray(value) ? value : [value];
        const rows = await Promise.all(ids.map((id) => api.lookup(schema.reference!, `include=${encodeURIComponent(String(id))}`)));
        names[key] = rows.flat().map((row) => `${row.code} — ${row.name}`).join(", ") || "—";
      }));
      setReferences(names); setRecord(current);
    } catch (e) { setError(e instanceof Error ? e.message : "Cannot open this record."); }
    finally { setBusy(false); }
  }
  if (loading) return <ActivityIndicator style={styles.screen} />;
  if (!user) return <Redirect href="/login" />;
  return <ScrollView style={styles.screen} contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
    <Text style={styles.eyebrow}>SHARED BUSINESS RECORDS</Text><Text style={styles.title}>{resource?.title || "Master Data"}</Text><Text style={styles.subtitle}>Live company records from the shared API. Manage master data in the browser workspace. A connection is required.</Text>
    {error !== "" && <Text accessibilityRole="alert" style={styles.error}>{error}</Text>}
    {busy && <ActivityIndicator />}
    {record ? <><Button title="Back to records" secondary onPress={() => { setRecord(null); setError(""); }} /><View style={styles.card}><Text style={styles.heading}>{String(record.values.name)}</Text><Text style={styles.small}>{String(record.values.code)} · {record.values.is_active ? "Active" : "Inactive"}</Text>{Object.entries(record.values).filter(([key]) => !["name", "code", "version", "bank_account", "clear_bank_account"].includes(key)).map(([key, value]) => <View key={key} style={{ gap: 4 }}><Text style={styles.label}>{label(key)}</Text><Text style={styles.subtitle}>{references[key] || readable(value)}</Text></View>)}{record.bank_account_masked && <Text style={styles.subtitle}>Bank account: {record.bank_account_masked}</Text>}<Text style={styles.small}>Updated {new Date(record.updated_at).toLocaleString()}</Text></View><Button title="Refresh record" onPress={() => void open(record)} disabled={busy} /></> : resource ? <>
      <Button title="All masters" secondary onPress={() => { setResource(null); setResult(null); setSearch(""); setQuery(""); setPage(1); setError(""); }} />
      <TextInput accessibilityLabel="Search master records" placeholder="Search code or name…" value={search} style={styles.input} onChangeText={setSearch} onSubmitEditing={() => { setQuery(search); setPage(1); }} returnKeyType="search" />
      <Button title="Search" onPress={() => { setQuery(search); setPage(1); }} />
      {result?.items.map((item) => <Pressable accessibilityRole="button" accessibilityLabel={`Open ${String(item.values.name)}`} disabled={busy} style={styles.card} key={item.id} onPress={() => void open(item)}><Text style={styles.heading}>{String(item.values.name)}</Text><Text style={styles.small}>{String(item.values.code)} · {!item.values.is_active ? "Inactive" : String(item.values.status || "Active")} →</Text></Pressable>)}
      {result?.items.length === 0 && <Text style={styles.subtitle}>No records found.</Text>}
      <Text style={styles.small}>Page {page} · {result?.total ?? 0} records</Text><View style={styles.row}><Button title="Previous" secondary disabled={page === 1} onPress={() => setPage(page - 1)} /><Button title="Next" secondary disabled={!result || page * result.page_size >= result.total} onPress={() => setPage(page + 1)} /></View>
      <Button title="Refresh list" secondary onPress={() => setRevision((v) => v + 1)} />
    </> : <>{catalog.map((item) => <Pressable accessibilityRole="button" key={item.key} style={styles.card} onPress={() => { setResource(item); setResult(null); }}><Text style={styles.heading}>{item.title}</Text><Text style={styles.small}>View shared records →</Text></Pressable>)}<Button title="Refresh masters" secondary onPress={() => setRevision((v) => v + 1)} /></>}
  </ScrollView>;
}
