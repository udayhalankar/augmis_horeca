"use client";
/* A provider's profile as requesters see it (once the provider responded to their request), and ratings shared by several pages. */
import {useEffect, useState, type FormEvent, type ReactNode} from "react";
import Link from "next/link";
import {useParams} from "next/navigation";
import {ArrowLeft, BadgeCheck, MapPin, Star} from "lucide-react";
import {api} from "@/lib/api";
import {PortalFrame, Problem, day} from "./portal";

export type Rating = {average: number | null; count: number};
export type Review = {id: string; stars: number; comment: string; reply: string; replied_at: string | null; created_at: string; hidden?: boolean; hidden_note?: string};
type Profile = {id: string; name: string; approved: boolean; native_place: string; native_district: string; places: string[]; services: string[]; about: string; languages: string[];
  experience: string; qualification: string; qualification_checked: boolean; police_checked: boolean; since: string; jobs_completed: number; rating: Rating; reviews: Review[]; has_photo: boolean; mine: boolean};

export function Stars({n, label}: {n: number; label?: string}) {
  return <span className="rcl-stars" role="img" aria-label={label ?? `${n} out of 5 stars`}>{[1, 2, 3, 4, 5].map(i => <Star key={i} aria-hidden="true" className={i <= Math.round(n) ? "" : "is-off"} fill={i <= Math.round(n) ? "currentColor" : "none"}/>)}</span>;
}

export function RatingLine({rating}: {rating: Rating}) {
  return rating.count ? <span className="rcl-rating"><Stars n={rating.average || 0}/>{rating.average?.toFixed(1)} · {rating.count} rating{rating.count > 1 ? "s" : ""}</span>
    : <span className="rcl-rating">No ratings yet</span>;
}

export function ReviewItem({r, by, children}: {r: Review; by?: string; children?: ReactNode}) {
  return <li><span><Stars n={r.stars}/> <small className="muted">{day(r.created_at)}</small>{r.hidden && <span className="rcl-badge-wait"> Hidden by SevaSutra{r.hidden_note ? `: ${r.hidden_note}` : ""}</span>}</span>
    {r.comment && <p>“{r.comment}”</p>}{r.reply && <p className="rcl-reply"><strong>{by || "Provider"}:</strong> {r.reply}</p>}{children}</li>;
}

/** Stars and a comment, once the work is completed. */
export function ReviewForm({caseId, provider, onDone}: {caseId: string; provider: string; onDone: (x: unknown) => void}) {
  const [stars, setStars] = useState(0); const [comment, setComment] = useState(""); const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(false);
  async function send(e: FormEvent) {
    e.preventDefault(); setError(null);
    if (!stars) { setError(new Error("Choose 1 to 5 stars.")); return; }
    setBusy(true);
    try { onDone(await api.request(`/reclaim/portal/requests/${caseId}/review`, "POST", {stars, comment})); } catch (x) { setError(x); } finally { setBusy(false); }
  }
  return <form method="post" className="rcl-plain" onSubmit={e => void send(e)}><fieldset disabled={busy} className="rcl-plain">
    <p className="muted">How was the work by {provider}? Your rating and comment are shown on their profile, without your name.</p>
    <div className="rcl-star-input" role="radiogroup" aria-label="Your rating">{[1, 2, 3, 4, 5].map(i =>
      <button key={i} type="button" role="radio" aria-checked={stars === i} aria-label={`${i} star${i > 1 ? "s" : ""}`} className={i <= stars ? "is-on" : ""} onClick={() => setStars(i)}>
        <Star aria-hidden="true" fill={i <= stars ? "currentColor" : "none"}/></button>)}</div>
    <label>Comment {stars > 0 && stars <= 2 ? "" : <span className="muted">(optional)</span>}<textarea rows={3} maxLength={1000} required={stars > 0 && stars <= 2} minLength={stars > 0 && stars <= 2 ? 10 : 0} value={comment} onChange={e => setComment(e.target.value)}/>
      <small>{stars > 0 && stars <= 2 ? "Tell other families what went wrong." : "What went well, or what could be better."} No phone numbers or links.</small></label>
    <Problem error={error}/>
    <div><button className="button-primary">{busy ? "Sending…" : "Send rating"}</button></div></fieldset></form>;
}

export function ReclaimProvider() { return <PortalFrame><ProviderPage/></PortalFrame>; }

function ProviderPage() {
  const {id} = useParams<{id: string}>();
  const [p, setP] = useState<Profile | null>(null); const [error, setError] = useState<unknown>(null);
  useEffect(() => { void api.request<Profile>(`/reclaim/portal/providers/${id}`).then(setP).catch(setError); }, [id]);
  const back = <p><Link href={p?.mine ? "/reclaim-portal/account" : "/reclaim-portal/requests"} className="rcl-back"><ArrowLeft aria-hidden="true"/>{p?.mine ? "Account" : "My requests"}</Link></p>;
  if (!p) return <>{back}<Problem error={error}/></>;
  return <>{back}
    {p.mine && <p className="rcl-note">This is how requesters see your profile once you respond to their request.</p>}
    <section className="rcl-card"><div className="rcl-profile-head">
      {/* eslint-disable-next-line @next/next/no-img-element -- a private photo served through the signed-in API proxy */}
      {p.has_photo ? <img className="rcl-avatar" src={`/api/reclaim/portal/providers/${p.id}/photo`} alt={`Live photo of ${p.name}`}/> : <span className="rcl-avatar" aria-hidden="true"/>}
      <div><h1>{p.name}</h1><p><MapPin aria-hidden="true" width={14} height={14}/> {p.native_place}{p.native_district && `, ${p.native_district}`}</p>
        <p><RatingLine rating={p.rating}/></p>
        <p className="muted">{p.jobs_completed} job{p.jobs_completed === 1 ? "" : "s"} completed through SevaSutra · on SevaSutra since {day(p.since)}</p></div></div>
      {p.approved && <p><span className="rcl-badge-ok"><BadgeCheck aria-hidden="true" width={14} height={14}/>PAN and documents checked by SevaSutra</span></p>}
      {p.police_checked && <p><span className="rcl-badge-ok"><BadgeCheck aria-hidden="true" width={14} height={14}/>Police verification checked by SevaSutra</span></p>}</section>
    {p.about && <section className="rcl-card"><h2>About</h2><p>{p.about}</p></section>}
    <section className="rcl-card"><h2>Services and places</h2>
      <p className="rcl-legend">Services</p><div className="rcl-tags">{p.services.map(x => <span key={x}>{x}</span>)}</div>
      <p className="rcl-legend">Places served</p><div className="rcl-tags">{p.places.map(x => <span key={x}>{x}</span>)}</div>
      {p.languages.length > 0 && <><p className="rcl-legend">Languages</p><div className="rcl-tags">{p.languages.map(x => <span key={x}>{x}</span>)}</div></>}</section>
    <section className="rcl-card"><h2>Experience and qualification</h2>
      <p>{p.experience}</p>
      {p.qualification && <><p className="rcl-legend">Qualification</p><p>{p.qualification}</p>
        {p.qualification_checked ? <p><span className="rcl-badge-ok"><BadgeCheck aria-hidden="true" width={14} height={14}/>Checked by SevaSutra against the proof</span></p>
          : <p><span className="rcl-badge-wait">Recently changed; SevaSutra has not checked it yet</span></p>}</>}</section>
    <section className="rcl-card"><h2>Ratings and reviews</h2>
      {p.reviews.length ? <ul className="rcl-reviews">{p.reviews.map(r => <ReviewItem key={r.id} r={r} by={p.name}/>)}</ul> : <p className="muted">No reviews yet.</p>}</section></>;
}
