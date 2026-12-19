"use client";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { getDevicePosition, inApp } from "@/lib/device";
import { ApiError, type CRMFieldState, type CRMPosition, type CRMRecord, type CRMVisitFinish } from "@nexahoreca/api-client";
import { enqueueCRMNote, synchronizeCRMNotes, type CRMNoteDraft, type CRMNoteStore } from "@nexahoreca/shared";
import { api } from "@/lib/api";
import { useSession } from "@/components/session-provider";
import { ErrorMessage } from "@/components/masters/master-workspace";
import {AutoCheckIn} from "./auto-checkin";
import {LocationPicker} from '@/components/ui/location-picker';
import {ReferenceInput} from '@/components/ui/reference-input';
import { title } from "@/components/masters/schema-form";

const draftStore: CRMNoteStore = {
  async list(scope) { return JSON.parse(localStorage.getItem(`nexa-crm-notes:${scope}`) || "[]") as CRMNoteDraft[]; },
  async put(scope, draft) {
    const save = async () => { const entries = await this.list(scope); if (entries.some((d) => d.visit_id === draft.visit_id)) throw new Error("Review the existing device draft first."); localStorage.setItem(`nexa-crm-notes:${scope}`, JSON.stringify([...entries, draft])); };
    if (navigator.locks) await navigator.locks.request(`nexa-crm-notes:${scope}`, save); else await save();
  },
  async remove(scope, id) {
    const remove = async () => { localStorage.setItem(`nexa-crm-notes:${scope}`, JSON.stringify((await this.list(scope)).filter((d) => d.command_id !== id))); };
    if (navigator.locks) await navigator.locks.request(`nexa-crm-notes:${scope}`, remove); else await remove();
  },
};
export function getBrowserPosition(): Promise<CRMPosition> {
  if (inApp()) return getDevicePosition().then((p) => ({ latitude: p.latitude, longitude: p.longitude, accuracy_metres: p.accuracy_m, captured_at: p.captured_at }));   // the NexaHORECA app reads it
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) { reject(new Error("Geolocation is unavailable on this device.")); return; }
    navigator.geolocation.getCurrentPosition((p) => resolve({ latitude: p.coords.latitude, longitude: p.coords.longitude, accuracy_metres: p.coords.accuracy, captured_at: new Date(p.timestamp).toISOString() }),
      (error) => reject(new Error(error.code === 1
        ? "Location access is blocked. Allow location for this site in your browser settings, then retry. If GPS cannot be used, enter a reason below and submit an unverified record for manager review."
        : error.code === 3
          ? "Location capture timed out. Retry where GPS is available, or enter a reason below and submit an unverified record for manager review."
          : "Your device could not determine its location. Check location services and retry, or enter a reason below and submit an unverified record for manager review.")), { enableHighAccuracy: true, maximumAge: 0, timeout: 15000 });
  });
}
export function FieldDay({ canWrite }: { canWrite: boolean }) {
  const { user } = useSession(); const scope = `${user?.company_id}:${user?.id}`;
  const [state, setState] = useState<CRMFieldState | null>(null); const [plans, setPlans] = useState<CRMRecord[]>([]); const [planId, setPlanId] = useState<string | null>(null);
  const [kind, setKind] = useState("prospects");
  const [target, setTarget] = useState("");
  const [plannedPin,setPlannedPin]=useState<string|null>(null);const [exceptionReason,setExceptionReason]=useState("");
  const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false); const [message, setMessage] = useState("");
  const [drafts, setDrafts] = useState<CRMNoteDraft[]>([]); const [review, setReview] = useState<{ draft: CRMNoteDraft; current: CRMRecord } | null>(null);
  const load = useCallback(async () => { setState(await api.crmFieldState()); }, []);
  useEffect(() => { void api.crmFieldState().then(setState).catch(setError); }, []);
  useEffect(() => { void draftStore.list(scope).then(setDrafts).catch(setError); }, [scope]);
  useEffect(() => { if (state?.today && user) void api.crmList("work-plans", new URLSearchParams({ work_date: state.today, status: "planned", executive_id: user.id, page_size: "100" }).toString()).then((r) => setPlans(r.items)).catch(setError); }, [state?.today, state?.visit?.id, user]);
  async function act(action: "start" | "end" | "visit",manual=false) {
    setBusy(true); setError(null); setMessage("");
    try {
      const position = manual?null:await getBrowserPosition();
      if (action === "visit") await api.crmStartVisit({ command_id: crypto.randomUUID(), position, planned_location_id:plannedPin,exception_reason:manual?exceptionReason:"", prospect_id: kind === "prospects" ? target : null, customer_id: kind === "customers" ? target : null, work_plan_id: planId });
      else await api.crmDay(action, { command_id: crypto.randomUUID(), position,exception_reason:manual?exceptionReason:"" });
      await load(); setPlanId(null); setMessage(manual?"Manual / unverified record saved; manager review is pending.":action === "visit" ? "GPS visit check-in recorded." : action === "start" ? "Day started." : "Day ended.");
    } catch (e) { setError(e); } finally { setBusy(false); }
  }
  async function queue(visit: CRMRecord, notes: string) {
    await enqueueCRMNote(draftStore, scope, { visit_id: visit.id, command_id: crypto.randomUUID(), version: Number(visit.values.version), notes });
    setDrafts(await draftStore.list(scope)); setMessage("Visit notes saved on this device. Synchronization is pending.");
  }
  async function sync() {
    setBusy(true); setError(null);
    try { await synchronizeCRMNotes(draftStore, scope, (d) => api.crmVisitNote(d.visit_id, { command_id: d.command_id, version: d.version, notes: d.notes })); await load(); setMessage("Visit notes synchronized."); }
    catch (e) { setError(e instanceof ApiError && e.status === 409 ? new Error("The visit changed. Drafts are retained. Use Review draft to compare with the current server notes.") : e); }
    finally { setDrafts(await draftStore.list(scope)); setBusy(false); }
  }
  async function resolveDraft() {
    if (!review) return; setBusy(true); setError(null);
    try { await api.crmVisitNote(review.draft.visit_id, { command_id: crypto.randomUUID(), version: Number(review.current.values.version), notes: review.draft.notes }); await draftStore.remove(scope, review.draft.command_id); setDrafts(await draftStore.list(scope)); setReview(null); await load(); }
    catch (e) { setError(e); } finally { setBusy(false); }
  }
  return <><section className="panel"><h2>Attendance · {state?.today || "…"}</h2><p>{state?.attendance ? `Day started ${state.attendance.facts.started_at} · ${state.attendance.facts.working_hours} hours` : "Start your day before recording visits."}</p><p className="muted">Location is captured only when you press Start Day, End Day or GPS check-in.</p><div className="form-actions"><button disabled={!canWrite || busy || !!state?.attendance} onClick={() => void act("start")}>Start Day</button><button className="button-secondary" disabled={!canWrite || busy || !state?.attendance || !!state?.visit} onClick={() => void act("end")}>End Day</button><button className="button-text" disabled={busy} onClick={() => void load().catch(setError)}>Refresh field status</button></div></section><ErrorMessage error={error} />{message && <p role="status" className="success-notice">{message}</p>}
    {drafts.length > 0 && <section className="panel"><h2>Pending visit notes ({drafts.length})</h2><p>Drafts remain on this device and are visible only to this signed-in account.</p>{drafts.map((d) => <div key={d.command_id}><p>{d.notes}</p><button className="button-secondary" disabled={busy} onClick={() => { setBusy(true); void api.crmGet("visits", d.visit_id).then((current) => setReview({ draft: d, current })).catch(setError).finally(() => setBusy(false)); }}>Review draft</button></div>)}<button disabled={busy || !canWrite} onClick={() => void sync()}>Synchronize notes</button>{review && <div className="crm-action-form"><h3>Review retained draft</h3><p>Current server notes: {String(review.current.facts.notes || "(empty)")}</p><p>Device draft: {review.draft.notes}</p><button disabled={busy || !canWrite} onClick={() => void resolveDraft()}>Replace server notes with this draft</button><button className="button-secondary" disabled={busy} onClick={() => { void draftStore.remove(scope, review.draft.command_id).then(() => draftStore.list(scope)).then((r) => { setDrafts(r); setReview(null); }).catch(setError); }}>Discard this device draft</button></div>}</section>}
    {!state?.visit && plans.length > 0 && <section className="panel"><h2>Today’s route & follow-ups</h2>{plans.map((p) => <div className="crm-inline" key={p.id}><p><strong>#{String(p.values.route_sequence)} · {String(p.values.title)}</strong><br />{p.labels.prospect_id || p.labels.customer_id} · {String(p.values.kind).replaceAll("_", " ")}</p>{p.values.kind === "visit" && <button className="button-secondary" disabled={busy} onClick={() => { setKind(p.values.prospect_id ? "prospects" : "customers"); setTarget(String(p.values.prospect_id || p.values.customer_id)); setPlanId(p.id); }}>Use route stop {String(p.values.route_sequence)}</button>}</div>)}</section>}
    <section className="panel"><h3>GPS unavailable / declined</h3><p>Record a manual, unverified exception for review. This never supplies GPS attendance proof.</p><label>Reason<input aria-label="GPS exception reason" value={exceptionReason} onChange={e=>setExceptionReason(e.target.value)} maxLength={2000}/></label><div className="form-actions"><button className="button-secondary" disabled={!canWrite||busy||!!state?.attendance||exceptionReason.trim().length<5} onClick={()=>void act('start',true)}>Start Day without GPS</button><button className="button-secondary" disabled={!canWrite||busy||!state?.attendance||!!state?.visit||exceptionReason.trim().length<5} onClick={()=>void act('end',true)}>End Day without GPS</button><button className="button-secondary" disabled={!canWrite||busy||!state?.attendance||!!state?.visit||!target||exceptionReason.trim().length<5} onClick={()=>void act('visit',true)}>Record unverified visit</button></div></section>
    {canWrite && state?.attendance && !state?.visit && <AutoCheckIn plans={plans} onError={setError} onCheckedIn={async name => { await load(); setMessage(`Checked in at ${name}. Add your visit summary below and finish the visit when you leave.`); }}/>}
    {state?.visit ? <VisitEditor key={state.visit.id+String(state.visit.values.version)} visit={state.visit} pending={drafts.some((d) => d.visit_id === state.visit?.id)} onQueue={queue} onFinish={() => void load().catch(setError)} /> : <section className="panel master-form"><h2>Verified visit</h2><label>Account type<select aria-label="Visit account type" value={kind} onChange={(e) => { setKind(e.target.value); setTarget(""); setPlannedPin(null); setPlanId(null); }}><option value="prospects">Prospect</option><option value="customers">Customer</option></select></label><label htmlFor="visit-account-input">Account</label><ReferenceInput inputId="visit-account-input" key={'account:'+kind} resource={`crm-${kind}`} label="Visit account" value={target} onChange={v=>{setTarget(String(v||''));setPlannedPin(null);setPlanId(null);}} disabled={!canWrite||busy} required/><LocationPicker key={'location:'+kind+target} label="Visit planning location" value={plannedPin} onChange={setPlannedPin} disabled={!canWrite||busy||!target} targetContext={target?(kind==='prospects'?'prospect_id=':'customer_id=')+target:undefined}/><p className="muted">{planId ? "This check-in will complete the selected route stop when you finish the visit. " : ""}Your manager must set reference coordinates. The server checks distance, accuracy and capture time.</p><button disabled={!canWrite || busy || !state?.attendance || !target} onClick={() => void act("visit")}>{busy ? "Capturing GPS…" : "GPS check-in"}</button></section>}</>;
}

function VisitEditor({ visit, pending, onQueue, onFinish }: { visit: CRMRecord; pending: boolean; onQueue: (visit: CRMRecord, notes: string) => Promise<void>; onFinish: () => void }) {
  const [notes, setNotes] = useState(String(visit.facts.notes || ""));
  const [outcome, setOutcome] = useState<CRMVisitFinish["outcome"]>("interested");
  const [next, setNext] = useState(""); const [date, setDate] = useState("");
  const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false);
  async function finish(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError(null);
    try { if (pending) throw new Error("Synchronize or review your pending notes before finishing the visit."); await api.crmFinishVisit(visit.id, { command_id: crypto.randomUUID(), version: Number(visit.values.version), notes, outcome, next_action: next, follow_up_date: date || null }); onFinish(); }
    catch (e) { setError(e); } finally { setBusy(false); }
  }
  return <form className="panel master-form" onSubmit={(e) => void finish(e)}><h2>Visit in progress · {visit.labels.prospect_id || visit.labels.customer_id}</h2><p className="muted">Verification: {String(visit.facts.verification_status||'gps_verified').replaceAll('_',' ')} · distance {visit.facts.distance_metres==null?'not measured':String(visit.facts.distance_metres)+' m'} · Started {String(visit.facts.started_at)}</p><ErrorMessage error={error} /><label>Visit summary<textarea aria-label="Visit notes" placeholder="What was discussed, outcomes, orders, next steps…" maxLength={5000} value={notes} onChange={(e) => setNotes(e.target.value)} /></label><label>Outcome<select aria-label="Visit outcome" value={outcome} onChange={(e) => setOutcome(e.target.value as CRMVisitFinish["outcome"])}>{["interested", "order_expected", "follow_up", "not_interested", "unavailable"].map((v) => <option key={v} value={v}>{title(v)}</option>)}</select></label><label>Next action<input aria-label="Next action" maxLength={300} value={next} onChange={(e) => setNext(e.target.value)} /></label><label>Follow-up date<input aria-label="Follow-up date" type="date" value={date} onChange={(e) => setDate(e.target.value)} /></label><div className="form-actions"><button type="button" className="button-secondary" disabled={busy || pending} onClick={() => { setBusy(true); void onQueue(visit, notes).catch(setError).finally(() => setBusy(false)); }}>Save notes on device</button><button type="submit" disabled={busy || pending}>Finish visit</button></div></form>;
}



