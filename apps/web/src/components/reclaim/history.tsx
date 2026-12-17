"use client";
/* A request's history: what happened, when, and who did it. The server sends only the lines this person may read. */
import {useState} from "react";
import {History as HistoryIcon} from "lucide-react";

export type Event = {at: string; actor: "requester" | "provider" | "staff" | "arbitrator" | "system"; kind: string; text: string};
const WHO = {requester: "Requester", provider: "Provider", staff: "SevaSutra", arbitrator: "Arbitrator", system: "SevaSutra"};
const when = (x: string) => new Date(x).toLocaleString("en-IN", {day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit"});
const SHOWN = 6;

export function History({events}: {events?: Event[]}) {
  const [all, setAll] = useState(false);
  if (!events?.length) return null;
  const list = [...events].reverse(); const shown = all ? list : list.slice(0, SHOWN);
  return <section className="rcl-card rcl-history" id="history"><h2><HistoryIcon aria-hidden="true"/>History</h2>
    <ol>{shown.map((e, n) => <li key={`${e.at}-${n}`} className={`is-${e.actor}`}><time dateTime={e.at}>{when(e.at)}</time><span className="rcl-who-tag">{WHO[e.actor]}</span><p>{e.text}</p></li>)}</ol>
    {list.length > SHOWN && <button type="button" className="rcl-link" onClick={() => setAll(!all)}>{all ? "Show less" : `Show all ${list.length}`}</button>}</section>;
}
