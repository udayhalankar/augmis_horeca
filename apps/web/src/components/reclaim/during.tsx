"use client";
/* While the work is going on: a web meeting either side can set after payment, the provider's Start service (which shares
   their location until they mark the job complete), and, for the requester, where the provider is. */
import {useEffect, useRef, useState, type FormEvent} from "react";
import {MapPin, Navigation, Play, Video, X} from "lucide-react";
import {api} from "@/lib/api";
import {Problem} from "./portal";
import {DENIED, canOpenSettings, getLocation, openAppSettings} from "./location";
import {WhenPicker} from "./pickers";

export type Meeting = {kind: "link" | "jitsi"; url: string; at: string};
export type Spot = {lat: string; lng: string; accuracy: number; at: string; map: string};
const SHARE_EVERY = 30_000;

const when = (x: string) => new Date(x).toLocaleString("en-IN", {weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit"});
const ago = (x: string) => { const s = Math.max(0, Math.round((Date.now() - new Date(x).getTime()) / 1000)); return s < 60 ? "just now" : s < 3600 ? `${Math.round(s / 60)} min ago` : `${Math.round(s / 3600)} h ago`; };
const localInput = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);

export function MeetingCard({caseId, meeting, canSet, onChange}: {caseId: string; meeting: Meeting | null; canSet: boolean; onChange: (next: unknown) => void}) {
  const [open, setOpen] = useState(false); const [kind, setKind] = useState<"link" | "jitsi">("link"); const [url, setUrl] = useState("");
  const [date, setDate] = useState(() => localInput(new Date(Date.now() + 86400000)).slice(0, 10)); const [time, setTime] = useState("10:00"); const [whenOpen, setWhenOpen] = useState(false); const [busy, setBusy] = useState(false); const [error, setError] = useState<unknown>(null);
  const now = new Date(); const today = localInput(now).slice(0, 10); now.setDate(now.getDate() + 364); const yearAhead = localInput(now).slice(0, 10);
  async function save(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError(null);
    try { onChange(await api.request(`/reclaim/portal/jobs/${caseId}/meeting`, "PUT", {kind, url: kind === "link" ? url.trim() : "", at: new Date(`${date}T${time}`).toISOString()})); setOpen(false); }
    catch (x) { setError(x); } finally { setBusy(false); }
  }
  async function cancel() { setBusy(true); setError(null); try { onChange(await api.request(`/reclaim/portal/jobs/${caseId}/meeting`, "DELETE")); } catch (x) { setError(x); } finally { setBusy(false); } }
  if (!meeting && !canSet) return null;
  return <section className="rcl-card" id="meeting"><h2><Video aria-hidden="true"/>Web meeting</h2>
    {meeting ? <><p><strong>{when(meeting.at)}</strong> · {meeting.kind === "jitsi" ? "Jitsi video room" : new URL(meeting.url).host}</p>
        <div className="rcl-row"><a className="button-primary" href={meeting.url} target="_blank" rel="noopener noreferrer"><Video aria-hidden="true"/>Join meeting</a>
          {canSet && !open && <button type="button" className="button-secondary" onClick={() => setOpen(true)}>Change</button>}
          {canSet && <button type="button" className="button-text danger" disabled={busy} onClick={() => void cancel()}><X aria-hidden="true"/>Cancel meeting</button>}</div>
        <small className="muted">Opens in the meeting app or your browser. Join at the time above.</small></>
      : !open && <><p className="muted">Want to watch the ritual or talk face to face? Set a video meeting; the other side is told.</p>
        <div><button type="button" className="button-secondary" onClick={() => setOpen(true)}><Video aria-hidden="true"/>Set a web meeting</button></div></>}
    {open && <form className="rcl-plain rcl-meeting" onSubmit={e => void save(e)}>
      <div className="rcl-segment" role="radiogroup" aria-label="Meeting">
        <label className={kind === "link" ? "is-on" : ""}><input type="radio" name="meeting-kind" checked={kind === "link"} onChange={() => setKind("link")}/>Paste a link</label>
        <label className={kind === "jitsi" ? "is-on" : ""}><input type="radio" name="meeting-kind" checked={kind === "jitsi"} onChange={() => setKind("jitsi")}/>Create a Jitsi room</label></div>
      {kind === "link" ? <label>Meeting link<input type="url" required maxLength={500} placeholder="https://meet.google.com/…" value={url} onChange={e => setUrl(e.target.value)}/><small>Google Meet, Zoom, WhatsApp or any https link.</small></label>
        : <p className="muted">SevaSutra makes a private Jitsi room. The first person to join may be asked to sign in with Google or GitHub to open it.</p>}
      <div className="rcl-field"><WhenPicker label="Meeting" day={date} time={time} onChange={(d, t) => { if (d) setDate(d); setTime(t); }} min={today} max={yearAhead}
        open={whenOpen} onToggle={() => setWhenOpen(o => !o)}/></div>
      <div className="rcl-row"><button className="button-primary" disabled={busy}>{busy ? "Saving…" : "Save meeting"}</button><button type="button" className="button-text" onClick={() => setOpen(false)}>Cancel</button></div></form>}
    <Problem error={error}/></section>;
}

/** The provider: Start service (with their location), then their location is sent every half minute while this page is open. */
export function ServiceCard({caseId, started, sharing, canStart, onChange}: {caseId: string; started: string | null; sharing: boolean; canStart: boolean; onChange: (next: unknown) => void}) {
  const [busy, setBusy] = useState(false); const [error, setError] = useState<unknown>(null); const [last, setLast] = useState<string>(""); const [problem, setProblem] = useState("");
  const stop = useRef(false);
  useEffect(() => {
    if (!sharing) return; stop.current = false;
    const send = () => getLocation().then(p => api.request<{sharing: boolean}>(`/reclaim/portal/work/${caseId}/location`, "POST", p))
      .then(r => { if (!r.sharing) stop.current = true; setLast(new Date().toISOString()); setProblem(""); })
      .catch((x: Error) => setProblem(x.message));
    void send(); const timer = setInterval(() => { if (!stop.current) void send(); }, SHARE_EVERY);
    return () => clearInterval(timer);
  }, [sharing, caseId]);
  async function begin() {
    setBusy(true); setError(null);
    try { const location = await getLocation(); onChange(await api.request(`/reclaim/portal/work/${caseId}/start`, "POST", {location})); }
    catch (x) { setError(x); } finally { setBusy(false); }
  }
  if (!started && !canStart) return null;
  return <section className="rcl-card" id="live"><h2><Navigation aria-hidden="true"/>Service</h2>
    {!started ? <><p className="muted">When you begin the work, tap Start service. SevaSutra shares your location with the requester until you mark the job complete.</p>
        <div><button type="button" className="button-primary" disabled={busy} onClick={() => void begin()}><Play aria-hidden="true"/>{busy ? "Finding your location…" : "Start service"}</button></div></>
      : sharing ? <div className="rcl-live" role="status"><span className="rcl-dot" aria-hidden="true"/><div><strong>Started {when(started)}. Sharing your location with the requester.</strong>
          <small>{last ? `Last sent ${ago(last)}.` : "Sending…"} Keep SevaSutra open while you work; sharing stops when you mark the job complete.</small></div></div>
      : <p className="muted">Started {when(started)}. Location sharing has ended.</p>}
    {problem && <p role="alert" className="error-box">{problem}</p>}<Problem error={error}/>
    {[problem, error instanceof Error ? error.message : ""].includes(DENIED) && canOpenSettings() && <div><button type="button" className="button-secondary" onClick={openAppSettings}>Open settings</button></div>}</section>;
}

/** The requester: where the provider is while the service runs. Refreshes every half minute. */
export function ProviderLocation({other, started, spot, sharing, reload}: {other: string; started: string | null; spot: Spot | null | undefined; sharing: boolean; reload: () => void}) {
  useEffect(() => { if (!sharing) return; const t = setInterval(reload, SHARE_EVERY); return () => clearInterval(t); }, [sharing, reload]);
  if (!started) return null;
  return <section className="rcl-card" id="live"><h2><MapPin aria-hidden="true"/>Where {other} is</h2>
    {sharing && spot ? <div className="rcl-live" role="status"><span className="rcl-dot" aria-hidden="true"/><div><strong>{other} started the service {when(started)}.</strong>
        <small>Location updated {ago(spot.at)}{spot.accuracy ? `, within about ${spot.accuracy} m` : ""}.</small></div>
        <a className="button-secondary" href={spot.map} target="_blank" rel="noopener noreferrer"><MapPin aria-hidden="true"/>Open map</a></div>
      : <p className="muted">{sharing ? "Waiting for the first location…" : `${other} has finished; location sharing has ended.`}</p>}</section>;
}
