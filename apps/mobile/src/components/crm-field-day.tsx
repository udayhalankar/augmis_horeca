import { useEffect, useRef, useState } from "react";
import { Image, Text, TextInput, View } from "react-native";
import * as Location from "expo-location";
import * as Crypto from "expo-crypto";
import { CameraView, useCameraPermissions } from "expo-camera";
import { ApiError, type CRMFieldState, type CRMRecord, type CRMVisitFinish } from "@nexahoreca/api-client";
import { enqueueCRMNote, synchronizeCRMNotes, type CRMNoteDraft } from "@nexahoreca/shared";
import { api, useSession } from "../session";
import { crmNoteStore } from "../crm-queue";
import { crmError } from "../crm-utils";
import { Button, styles } from "./ui";
import {NativeLocationPicker} from './location-picker';
import { CRMChoice } from "./crm-fields";

async function position() {
  const permission = await Location.requestForegroundPermissionsAsync();
  if (!permission.granted) throw new Error("Allow foreground location access to record attendance and visits.");
  const fix = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.High });
  if (fix.mocked) throw new Error("Use a device location without mock GPS enabled.");
  if (fix.coords.accuracy == null) throw new Error("GPS accuracy is unavailable; try outdoors.");
  return { latitude: fix.coords.latitude, longitude: fix.coords.longitude, accuracy_metres: fix.coords.accuracy, captured_at: new Date(fix.timestamp).toISOString() };
}
export function MobileFieldDay({ state, reload, canWrite }: { state: CRMFieldState | null; reload: () => Promise<void>; canWrite: boolean }) {
  const { user } = useSession(); const scope = `${user?.company_id}:${user?.id}`;
  const [plans, setPlans] = useState<CRMRecord[]>([]); const [planId, setPlanId] = useState<string | null>(null);
  const [plannedPin,setPlannedPin]=useState<string|null>(null);const [exceptionReason,setExceptionReason]=useState("");
  const [kind, setKind] = useState("prospects"); const [target, setTarget] = useState<string | null>(null);
  const [error, setError] = useState(""); const [message, setMessage] = useState(""); const [busy, setBusy] = useState(false);
  const [drafts, setDrafts] = useState<CRMNoteDraft[]>([]); const [review, setReview] = useState<{ draft: CRMNoteDraft; current: CRMRecord } | null>(null);
  useEffect(() => { void crmNoteStore.list(scope).then(setDrafts).catch((e) => setError(crmError(e))); }, [scope]);
  useEffect(() => { if (state?.today && user) void api.crmList("work-plans", new URLSearchParams({ work_date: state.today, status: "planned", executive_id: user.id, page_size: "100" }).toString()).then((r) => setPlans(r.items)).catch((e) => setError(crmError(e))); }, [state?.today, state?.visit?.id, user]);
  async function act(action: "start" | "end" | "visit",manual=false) {
    setBusy(true); setError("");
    try { const fix = manual?null:await position(); const command_id = Crypto.randomUUID();
      if (action === "visit") await api.crmStartVisit({ command_id, position: fix,planned_location_id:plannedPin,exception_reason:manual?exceptionReason:"", prospect_id: kind === "prospects" ? target : null, customer_id: kind === "customers" ? target : null, work_plan_id: planId });
      else await api.crmDay(action, { command_id, position: fix,exception_reason:manual?exceptionReason:"" });
      await reload(); setPlanId(null); setMessage(manual?"Manual / unverified record saved; review is pending.":action === "visit" ? "GPS check-in recorded." : action === "start" ? "Day started." : "Day ended.");
    } catch (e) { setError(crmError(e)); } finally { setBusy(false); }
  }
  async function queue(visit: CRMRecord, notes: string) {
    await enqueueCRMNote(crmNoteStore, scope, { command_id: Crypto.randomUUID(), visit_id: visit.id, version: Number(visit.values.version), notes });
    setDrafts(await crmNoteStore.list(scope)); setMessage("Visit notes saved on this device. Synchronize when connected.");
  }
  async function sync() {
    setBusy(true); setError("");
    try { await synchronizeCRMNotes(crmNoteStore, scope, (d) => api.crmVisitNote(d.visit_id, { command_id: d.command_id, version: d.version, notes: d.notes })); await reload(); setMessage("Visit notes synchronized."); }
    catch (e) { setError(e instanceof ApiError && e.status === 409 ? "Visit changed. Your drafts are retained. Review the current server notes before replacing them." : crmError(e)); }
    finally { setDrafts(await crmNoteStore.list(scope)); setBusy(false); }
  }
  return <><View style={styles.card}><Text style={styles.heading}>Attendance · {state?.today || "…"}</Text><Text>{state?.attendance ? `Started ${state.attendance.facts.started_at} · ${state.attendance.facts.working_hours} hours` : "Start your day before recording visits."}</Text><Text style={styles.subtitle}>Location is captured when you start/end the day or check in. No background tracking.</Text><Button title="Start Day" disabled={!canWrite || busy || !state || !!state.attendance} onPress={() => void act("start")} /><Button title="End Day" secondary disabled={!canWrite || busy || !state?.attendance || !!state.visit} onPress={() => void act("end")} /><Button title="Refresh field status" secondary disabled={busy} onPress={() => void reload().catch((e) => setError(crmError(e)))} /></View>{error ? <Text style={styles.error}>{error}</Text> : null}{message ? <Text style={styles.subtitle}>{message}</Text> : null}
    {drafts.length > 0 && <View style={styles.card}><Text style={styles.heading}>Pending visit notes ({drafts.length})</Text>{drafts.map((d) => <View key={d.command_id} style={{ gap: 8 }}><Text>{d.notes}</Text><Button title="Review draft" secondary disabled={busy} onPress={() => { setBusy(true); void api.crmGet("visits", d.visit_id).then((current) => setReview({ draft: d, current })).catch((e) => setError(crmError(e))).finally(() => setBusy(false)); }} /></View>)}<Button title="Synchronize notes" disabled={busy || !canWrite} onPress={() => void sync()} />{review && <View style={{ gap: 10 }}><Text>Server notes: {String(review.current.facts.notes || "(empty)")}</Text><Text>Device draft: {review.draft.notes}</Text><Button title="Replace server notes with draft" disabled={busy || !canWrite} onPress={() => { setBusy(true); void api.crmVisitNote(review.draft.visit_id, { command_id: Crypto.randomUUID(), version: Number(review.current.values.version), notes: review.draft.notes }).then(() => crmNoteStore.remove(scope, review.draft.command_id)).then(() => crmNoteStore.list(scope)).then(async (r) => { setDrafts(r); setReview(null); await reload(); }).catch((e) => setError(crmError(e))).finally(() => setBusy(false)); }} /><Button title="Discard this device draft" secondary disabled={busy} onPress={() => { void crmNoteStore.remove(scope, review.draft.command_id).then(() => crmNoteStore.list(scope)).then((r) => { setDrafts(r); setReview(null); }).catch((e) => setError(crmError(e))); }} /></View>}</View>}
    {!state?.visit && plans.length > 0 && <View style={styles.card}><Text style={styles.heading}>Today’s route & follow-ups</Text>{plans.map((p) => <View key={p.id} style={{ gap: 8 }}><Text>#{String(p.values.route_sequence)} · {String(p.values.title)}</Text><Text style={styles.subtitle}>{p.labels.prospect_id || p.labels.customer_id} · {String(p.values.kind).replaceAll("_", " ")}</Text>{p.values.kind === "visit" && <Button title={`Use route stop ${String(p.values.route_sequence)}`} secondary disabled={busy} onPress={() => { setKind(p.values.prospect_id ? "prospects" : "customers"); setTarget(String(p.values.prospect_id || p.values.customer_id)); setPlanId(p.id); }} />}</View>)}</View>}
    <View style={styles.card}><Text style={styles.heading}>GPS unavailable / declined</Text><Text>Manual records remain unverified and create a manager review task.</Text><TextInput style={styles.input} accessibilityLabel="GPS exception reason" placeholder="Reason for manual review" value={exceptionReason} onChangeText={setExceptionReason} maxLength={2000}/><Button title="Start Day without GPS" secondary disabled={!canWrite||busy||!!state?.attendance||exceptionReason.trim().length<5} onPress={()=>void act('start',true)}/><Button title="End Day without GPS" secondary disabled={!canWrite||busy||!state?.attendance||!!state?.visit||exceptionReason.trim().length<5} onPress={()=>void act('end',true)}/><Button title="Record unverified visit" secondary disabled={!canWrite||busy||!state?.attendance||!!state?.visit||!target||exceptionReason.trim().length<5} onPress={()=>void act('visit',true)}/></View>
    {state?.visit ? <MobileVisit key={state.visit.id+String(state.visit.values.version)} visit={state.visit} pending={drafts.some((d) => d.visit_id === state.visit?.id)} onQueue={queue} reload={reload} /> : <View style={styles.card}><Text style={styles.heading}>Verified visit</Text><View style={styles.row}><Button title="Prospect" secondary={kind !== "prospects"} disabled={busy} onPress={() => { setKind("prospects"); setTarget(null); setPlannedPin(null); setPlanId(null); }} /><Button title="Customer" secondary={kind !== "customers"} disabled={busy} onPress={() => { setKind("customers"); setTarget(null); setPlannedPin(null); setPlanId(null); }} /></View><CRMChoice resource={`crm-${kind}`} label="Visit account" value={target} onChange={(id) => { setTarget(id); setPlannedPin(null); setPlanId(null); }} disabled={busy} /><NativeLocationPicker key={kind+target} label="Visit planning location" value={plannedPin} onChange={setPlannedPin} disabled={!canWrite||busy||!target} targetContext={target?(kind==='prospects'?'prospect_id=':'customer_id=')+target:undefined}/><Text style={styles.subtitle}>{planId ? "This visit is linked to the selected route stop. " : ""}Your manager must set reference coordinates before GPS check-in.</Text><Button title={busy ? "Capturing GPS…" : "GPS check-in"} disabled={!canWrite || busy || !state?.attendance || !target} onPress={() => void act("visit")} /></View>}
  </>;
}
function MobileVisit({ visit, pending, onQueue, reload }: { visit: CRMRecord; pending: boolean; onQueue: (visit: CRMRecord, notes: string) => Promise<void>; reload: () => Promise<void> }) {
  const [notes, setNotes] = useState(String(visit.facts.notes || "")); const [outcome, setOutcome] = useState<CRMVisitFinish["outcome"]>("interested");
  const [next, setNext] = useState(""); const [date, setDate] = useState(""); const [busy, setBusy] = useState(false); const [error, setError] = useState("");
  async function finish() { setBusy(true); setError(""); try { await api.crmFinishVisit(visit.id, { command_id: Crypto.randomUUID(), version: Number(visit.values.version), notes, outcome, next_action: next, follow_up_date: date || null }); await reload(); } catch (e) { setError(crmError(e)); } finally { setBusy(false); } }
  return <View style={styles.card}><Text style={styles.heading}>Visit in progress · {visit.labels.prospect_id || visit.labels.customer_id}</Text><Text>Verification: {String(visit.facts.verification_status||'gps_verified').replaceAll('_',' ')} · distance {visit.facts.distance_metres==null?'not measured':String(visit.facts.distance_metres)+' m'}</Text>{error ? <Text style={styles.error}>{error}</Text> : null}<Text style={styles.label}>Visit notes</Text><TextInput accessibilityLabel="Visit notes" style={styles.input} multiline editable={!busy} value={notes} maxLength={5000} onChangeText={setNotes} /><Text style={styles.label}>Outcome</Text><View style={styles.row}>{(["interested", "order_expected", "follow_up", "not_interested", "unavailable"] as const).map((v) => <Button key={v} title={v.replaceAll("_", " ")} secondary={outcome !== v} disabled={busy} onPress={() => setOutcome(v)} />)}</View><Text style={styles.label}>Next action</Text><TextInput style={styles.input} value={next} maxLength={300} onChangeText={setNext} editable={!busy} /><Text style={styles.label}>Follow-up date (YYYY-MM-DD)</Text><TextInput style={styles.input} value={date} onChangeText={setDate} editable={!busy} /><Button title="Save notes on device" secondary disabled={busy || pending} onPress={() => { setBusy(true); void onQueue(visit, notes).catch((e) => setError(crmError(e))).finally(() => setBusy(false)); }} /><Button title="Finish visit" disabled={busy || pending} onPress={() => void finish()} /></View>;
}
export function ReceiptCamera({ expense, onChange }: { expense: CRMRecord; onChange: (r: CRMRecord) => void }) {
  const [permission, requestPermission] = useCameraPermissions(); const camera = useRef<CameraView>(null);
  const [visible, setVisible] = useState(false); const [ready, setReady] = useState(false); const [uri, setUri] = useState(""); const [busy, setBusy] = useState(false); const [error, setError] = useState("");
  async function open() { try { const result = permission?.granted ? permission : await requestPermission(); if (!result.granted) throw new Error("Allow camera access to capture a receipt."); setReady(false); setVisible(true); } catch (e) { setError(crmError(e)); } }
  async function capture() { setBusy(true); setError(""); try { const photo = await camera.current?.takePictureAsync({ quality: .65 }); if (photo) { setUri(photo.uri); setVisible(false); } } catch (e) { setError(crmError(e)); } finally { setBusy(false); } }
  async function upload() { setBusy(true); setError(""); try { const body = new FormData(); /* RN's FormData accepts local file descriptors. */ body.append("file", { uri, name: "receipt.jpg", type: "image/jpeg" } as unknown as Blob); await api.crmUploadReceipt(expense.id, body); onChange(await api.crmGet("expenses", expense.id)); setUri(""); } catch (e) { setError(crmError(e)); } finally { setBusy(false); } }
  return <View style={{ gap: 10 }}>{error ? <Text style={styles.error}>{error}</Text> : null}<Button title="Capture receipt" secondary disabled={busy} onPress={() => void open()} />{visible && <><CameraView ref={camera} style={{ height: 300, borderRadius: 12 }} facing="back" onCameraReady={() => setReady(true)} onMountError={(e) => setError(e.message)} /><Button title="Take receipt photo" disabled={!ready || busy} onPress={() => void capture()} /><Button title="Close camera" secondary disabled={busy} onPress={() => setVisible(false)} /></>}{uri ? <><Image source={{ uri }} style={{ height: 200, resizeMode: "contain" }} /><Text style={styles.subtitle}>Upload the receipt while connected. This photo is a temporary device preview.</Text><Button title="Upload receipt" disabled={busy} onPress={() => void upload()} /></> : null}</View>;
}

export function ReceiptReview({ expense }: { expense: CRMRecord }) {
  const [files, setFiles] = useState<import("@nexahoreca/api-client").Attachment[]>([]);
  const [preview, setPreview] = useState(""); const [error, setError] = useState(""); const [busy, setBusy] = useState(false);
  useEffect(() => { void api.crmFiles(expense.id).then(setFiles).catch((e) => setError(crmError(e))); }, [expense.id, expense.values.version]);
  async function view(id: string) {
    setBusy(true); setError("");
    try {
      const blob = await api.crmDownloadReceipt(expense.id, id);
      const uri = await new Promise<string>((resolve, reject) => { const reader = new FileReader(); reader.onload = () => resolve(String(reader.result)); reader.onerror = () => reject(new Error("Cannot display this receipt.")); reader.readAsDataURL(blob); });
      setPreview(uri);
    } catch (e) { setError(crmError(e)); } finally { setBusy(false); }
  }
  return <View style={{ gap: 10 }}><Text style={styles.heading}>Attached receipts</Text>{error ? <Text style={styles.error}>{error}</Text> : null}{files.length === 0 && <Text style={styles.subtitle}>No receipt attached.</Text>}{files.map((file) => <View key={file.id}><Text>{file.filename} · {file.size_bytes} bytes</Text>{file.content_type.startsWith("image/") ? <Button title={`View ${file.filename}`} secondary disabled={busy} onPress={() => void view(file.id)} /> : <Text style={styles.subtitle}>Review this PDF in the browser CRM before approving.</Text>}</View>)}{preview ? <Image source={{ uri: preview }} style={{ height: 400, resizeMode: "contain" }} /> : null}</View>;
}


