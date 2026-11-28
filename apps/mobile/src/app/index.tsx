import { useCallback, useEffect, useRef, useState } from "react";
import { Redirect, router } from "expo-router";
import { ActivityIndicator, Alert, AppState, Pressable, ScrollView, Text, TextInput, View } from "react-native";
import * as Crypto from "expo-crypto";
import * as Network from "expo-network";
import { BUSINESS_NAVIGATION, flushQueue, hasPermission, makeNoteOperation, visibleModules, type QueuedOperation } from "@nexahoreca/shared";
import type { SyncedNote } from "@nexahoreca/api-client";
import { Button, styles } from "../components/ui";
import { api, useSession } from "../session";
import { queueStore } from "../queue";

export default function Home() {
  const { user, loading, message, signOut } = useSession();
  const [text, setText] = useState("");
  const [entries, setEntries] = useState<QueuedOperation[]>([]);
  const [notes, setNotes] = useState<SyncedNote[]>([]);
  const [error, setError] = useState("");
  const [online, setOnline] = useState(false);
  const [busy, setBusy] = useState(false);
  const running = useRef(false);
  const scope = user ? `${user.company_id}:${user.id}` : "";
  const canSync = !!user && hasPermission(user.permissions, "platform.sync.write");
  const sync = useCallback(async () => {
    if (!scope || !canSync || running.current) return;
    running.current = true; setBusy(true);
    try {
      const network = await Network.getNetworkStateAsync();
      const connected = !!network.isConnected && network.isInternetReachable !== false;
      setOnline(connected);
      if (connected) {
        await flushQueue(scope, queueStore, api.synchronize);
        setNotes(await api.notes());
      }
      setEntries(await queueStore.list(scope));
      setError("");
    } catch (error) { setError(error instanceof Error ? error.message : "Cannot synchronize yet."); }
    finally { running.current = false; setBusy(false); }
  }, [scope, canSync]);
  useEffect(() => {
    if (scope && canSync) void queueStore.list(scope).then((pending) => { setEntries(pending); void sync(); });
    const network = Network.addNetworkStateListener(() => { void sync(); });
    const state = AppState.addEventListener("change", (value) => { if (value === "active") void sync(); });
    const interval = setInterval(() => { if (AppState.currentState === "active") void sync(); }, 30000);
    return () => { network.remove(); state.remove(); clearInterval(interval); };
  }, [sync, scope, canSync]);
  if (loading) return <ActivityIndicator style={styles.screen} />;
  if (!user) return <Redirect href="/login" />;
  if (user.permissions.includes('logistics.drive')&&!user.permissions.includes('logistics.all.view')) return <Redirect href="/logistics" />;
  if (user.permissions.includes('srm.portal')) return <Redirect href="/supplier" />;
  if (user.permissions.includes("commerce.customer")) return <Redirect href="/shop" />;
  async function save() {
    try {
      await queueStore.save(scope, { operation: makeNoteOperation(Crypto.randomUUID(), text, { user_id: user!.id, company_id: user!.company_id }), state: "pending", error: "" });
      setText(""); setEntries(await queueStore.list(scope)); void sync();
    } catch (error) { setError(error instanceof Error ? error.message : "Cannot save note."); }
  }
  async function logout() {
    const complete = async () => { await queueStore.clear(scope); await signOut(); };
    const pending = await queueStore.list(scope);
    if (pending.length) Alert.alert("Unsynced notes", "Sign out and discard the notes still waiting on this device?", [{ text: "Keep working", style: "cancel" }, { text: "Discard & sign out", style: "destructive", onPress: () => void complete() }]);
    else await complete();
  }
  return <ScrollView style={styles.screen} contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled"><Text style={styles.eyebrow}>{user.company_name.toUpperCase()}</Text>{user.permissions.includes("migration.view")&&<Button title="Data migration" secondary onPress={()=>router.push("/migration")}/>}<Text style={styles.title}>Hello, {user.full_name.split(" ")[0]}.</Text><Text style={styles.subtitle}>{user.roles.map((role) => role.replaceAll("_", " ")).join(", ")}</Text>{message && <Text style={styles.small}>{message}</Text>}<View style={[styles.card, { backgroundColor: "#163c52", borderColor: "#163c52" }]}><Text style={[styles.heading, { color: "white" }]}>Your workspace travels with you.</Text><Text style={[styles.subtitle, { color: "#b6d2df" }]}>The same account and business records, in the office and in the field.</Text></View>{hasPermission(user.permissions, "pricing.view") && <Button title="Price enquiry" onPress={() => router.push("/pricing")} />}<Text style={styles.heading}>Your modules</Text>{BUSINESS_NAVIGATION.map(group=>{const modules=visibleModules(user.permissions).filter(module=>(group.ids as readonly string[]).includes(module.id));if(!modules.length)return null;return <View key={group.label} style={{gap:10}}>{!user.permissions.includes('srm.portal')&&!user.permissions.includes('commerce.customer')&&<Text style={styles.heading}>{group.label}</Text>}{modules.map(module=><View key={module.id}>{module.id==='srm'&&user.permissions.includes('srm.internal')&&<Button secondary title="SRM & Sourcing" onPress={()=>router.push({pathname:'/procurement',params:{area:'srm'}})}/>}<Pressable accessibilityRole="button" onPress={()=>module.id==='srm'&&user.permissions.includes('srm.internal')?router.push({pathname:'/procurement',params:{area:'purchasing'}}):router.push({pathname:'/module',params:{id:module.id}})} style={styles.card}><Text style={styles.heading}>{module.icon} {module.id==='srm'&&user.permissions.includes('srm.internal')?'Purchasing / P2P':module.name}</Text><Text style={styles.small}>Open workspace →</Text></Pressable></View>)}</View>;})}{canSync && <View style={styles.card}><View style={styles.row}><Text style={styles.heading}>Field notes</Text><Text style={styles.small}>{online ? "Connected" : "Offline"} · {entries.length} pending</Text></View><Text style={styles.subtitle}>Save a note here and see it in your browser after synchronization.</Text><TextInput accessibilityLabel="New work note" style={[styles.input, { minHeight: 90, textAlignVertical: "top" }]} multiline maxLength={2000} placeholder="Add a work note…" value={text} onChangeText={setText} /><Button title="Save note" onPress={() => void save()} disabled={!text.trim()} /><Button title={busy ? "Syncing…" : "Sync now"} secondary onPress={() => void sync()} disabled={busy} />{error && <Text style={styles.error}>{error}</Text>}{entries.map((entry) => <View key={entry.operation.client_id} style={{ gap: 6 }}><Text>{entry.operation.payload.text}</Text><Text style={styles.small}>{entry.state === "needs_review" ? "Needs review" : "Pending sync"}{entry.error ? ` · ${entry.error}` : ""}</Text>{entry.state === "needs_review" && <Button title="Discard" secondary onPress={() => void queueStore.remove(scope, entry.operation.client_id).then(() => queueStore.list(scope)).then(setEntries)} />}</View>)}{notes.slice(0, 5).map((note) => <View key={note.id} style={{ gap: 6 }}><Text>{note.text}</Text><Text style={styles.small}>Synced · {new Date(note.created_at).toLocaleString()}</Text></View>)}</View>}{canSync && <Button title="Device tools" secondary onPress={() => router.push("/device-tools")} />}{user.permissions.includes("events.view")&&<Button title="Business events" secondary onPress={()=>router.push("/events")}/>}<Button title="Security & sessions" secondary onPress={() => router.push("/security")} /><Button title="Sign out" secondary onPress={() => void logout()} /></ScrollView>;
}

