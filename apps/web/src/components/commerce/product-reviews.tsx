"use client";
/* Product ratings & reviews: summary with star distribution, filter and sort, and a review form for signed-in business customers. */
import {useEffect, useState} from "react";
import {BadgeCheck, ChevronDown, Info, MessageSquareText, PenLine, Star} from "lucide-react";
import type {StoreRating, StoreReview, StoreReviews} from "@nexahoreca/api-client";
import {api} from "@/lib/api";
import {formatDate} from "@/lib/format";
import "./product-reviews.css";

export function Stars({value, size = 16, label}: {value: number; size?: number; label?: string}) {
  return <span className="prv-stars" role="img" aria-label={label ?? `${value} out of 5 stars`} style={{fontSize: size}}>
    {[1, 2, 3, 4, 5].map(i => <span key={i} className="prv-star" aria-hidden="true"><Star className="prv-star-bg"/><span style={{width: `${Math.max(0, Math.min(1, value - i + 1)) * 100}%`}}><Star className="prv-star-fg"/></span></span>)}
  </span>;
}

/** Compact "★ 4.6 (23)" used on product cards and under the product title. */
export function RatingBadge({rating, href}: {rating?: StoreRating | null; href?: string}) {
  if (!rating?.count) return null;
  const body = <><Star aria-hidden="true"/><b>{rating.average.toFixed(1)}</b><span>({rating.count})</span></>;
  const label = `Rated ${rating.average.toFixed(1)} out of 5 from ${rating.count} review${rating.count === 1 ? "" : "s"}`;
  return href ? <a className="prv-badge" href={href} aria-label={label}>{body}</a> : <span className="prv-badge" aria-label={label}>{body}</span>;
}

const initials = (name: string) => name.split(/\s+/).map(w => w[0]).join("").slice(0, 2).toUpperCase();

export function ProductReviews({slug, itemId, canShop, signedIn, onSignIn}: {slug: string; itemId: string; canShop: boolean; signedIn: boolean; onSignIn: () => void}) {
  const [data, setData] = useState<StoreReviews | null>(null);
  const [stars, setStars] = useState(""); const [sort, setSort] = useState("recent"); const [page, setPage] = useState(1);
  const [refresh, setRefresh] = useState(0);
  const [mine, setMine] = useState<{review: StoreReview | null; verified_purchase: boolean} | null>(null);
  const [writing, setWriting] = useState(false);
  const [draft, setDraft] = useState({rating: 0, title: "", body: ""});
  const [error, setError] = useState(""); const [busy, setBusy] = useState(false); const [notice, setNotice] = useState("");

  useEffect(() => { let live = true; void api.storeReviews(slug, itemId, new URLSearchParams({...(stars ? {stars} : {}), sort, page: String(page)}).toString()).then(r => { if (live) setData(r); }).catch(() => { if (live) setData(null); }); return () => { live = false; }; }, [slug, itemId, stars, sort, page, refresh]);
  useEffect(() => { let live = true; if (canShop) void api.myReview(itemId).then(r => { if (live) setMine(r); }).catch(() => undefined); return () => { live = false; }; }, [itemId, canShop, refresh]);

  function startWriting() {
    if (!canShop) { onSignIn(); return; }
    const r = mine?.review; setDraft({rating: r?.rating || 0, title: r?.title || "", body: r?.body || ""}); setError(""); setWriting(true);
  }
  async function save(e: React.FormEvent) {
    e.preventDefault(); if (!draft.rating) { setError("Choose a star rating."); return; }
    setBusy(true); setError("");
    try { await api.saveReview(itemId, {...draft, command_id: crypto.randomUUID()}); setWriting(false); setNotice("Thank you. Your review is published."); setPage(1); setRefresh(n => n + 1); }
    catch (x) { setError(x instanceof Error ? x.message : "The review could not be saved."); } finally { setBusy(false); }
  }
  async function remove() {
    setBusy(true); try { await api.deleteReview(itemId); setWriting(false); setNotice("Your review was removed."); setRefresh(n => n + 1); } catch (x) { setError(x instanceof Error ? x.message : "Could not remove the review."); } finally { setBusy(false); }
  }

  const summary = data?.summary; const count = summary?.count || 0;
  const hidden = mine?.review?.status === "hidden";
  return <section className="prv" id="reviews" aria-labelledby="prv-title">
    <h2 id="prv-title">Product ratings &amp; reviews</h2>
    <div className="prv-grid">
      <aside className="prv-side">
        {count ? <><strong className="prv-average">{summary!.average!.toFixed(1)}</strong><Stars value={summary!.average!} size={22}/><p className="prv-based">Based on {count} rating{count === 1 ? "" : "s"}</p>
          <ul className="prv-dist">{["5", "4", "3", "2", "1"].map(k => { const n = summary!.distribution[k] || 0; const pct = Math.round(n / count * 100); return <li key={k}>
            <button type="button" aria-pressed={stars === k} onClick={() => { setStars(stars === k ? "" : k); setPage(1); }} aria-label={`${k} star reviews: ${n}`}><span>{k}<Star aria-hidden="true"/></span><i><b className={`s${k}`} style={{width: `${pct}%`}}/></i><em>{pct}%</em></button></li>; })}</ul></>
          : <><strong className="prv-average is-empty">No ratings yet</strong><p className="prv-based">Be the first business to review this product.</p></>}
        {!hidden && <button type="button" className="button-primary prv-write" onClick={startWriting}><PenLine aria-hidden="true"/>{mine?.review ? "Edit your review" : canShop ? "Write a review" : signedIn ? "Reviews need a customer account" : "Sign in to review"}</button>}
        {hidden && <p className="prv-note">Your review was hidden by the store team. Contact customer care if you think this is a mistake.</p>}
        <details className="prv-help"><summary><Info aria-hidden="true"/>How do reviews work?<ChevronDown aria-hidden="true"/></summary>
          <p>Business customers can review any product after signing in, one review per business per product. <b>Verified purchase</b> means your business has a confirmed order containing this product.</p>
          <p>The store team may hide reviews that are abusive, off-topic or contain personal details.</p></details>
      </aside>

      <div className="prv-main">
        {notice && <p className="prv-notice" role="status">{notice}</p>}
        {writing && <form className="prv-form" onSubmit={save}>
          <fieldset className="prv-rate"><legend>Your rating</legend>{[1, 2, 3, 4, 5].map(n => <button key={n} type="button" aria-label={`${n} star${n === 1 ? "" : "s"}`} aria-pressed={draft.rating === n} className={n <= draft.rating ? "is-on" : ""} onClick={() => setDraft({...draft, rating: n})}><Star aria-hidden="true"/></button>)}<span>{["", "Poor", "Fair", "Good", "Very good", "Excellent"][draft.rating]}</span></fieldset>
          <label>Headline<input maxLength={120} value={draft.title} placeholder="What stood out?" onChange={e => setDraft({...draft, title: e.target.value})}/></label>
          <label>Review<textarea rows={4} maxLength={4000} value={draft.body} placeholder="Quality, packaging, how it performed in your kitchen…" onChange={e => setDraft({...draft, body: e.target.value})}/></label>
          {mine && <p className="prv-muted">{mine.verified_purchase ? <><BadgeCheck aria-hidden="true"/>Your review will show as a verified purchase.</> : "Your business has no confirmed order of this product yet, so the review will not carry the Verified purchase label."}</p>}
          {error && <p className="error-box" role="alert">{error}</p>}
          <div className="prv-form-actions"><button className="button-primary" disabled={busy}>{busy ? "Saving…" : mine?.review ? "Update review" : "Publish review"}</button><button type="button" className="button-secondary" disabled={busy} onClick={() => setWriting(false)}>Cancel</button>
            {mine?.review && <button type="button" className="button-text prv-delete" disabled={busy} onClick={() => void remove()}>Delete my review</button>}</div>
        </form>}

        {count > 0 && <div className="prv-toolbar"><span><b>{data!.total}</b> review{data!.total === 1 ? "" : "s"}{stars && <> with {stars} star{stars === "1" ? "" : "s"} · <button type="button" className="button-text" onClick={() => setStars("")}>Show all</button></>}</span>
          <label>Filter<select value={stars} onChange={e => { setStars(e.target.value); setPage(1); }}><option value="">All stars</option>{["5", "4", "3", "2", "1"].map(k => <option key={k} value={k}>{k} star{k === "1" ? "" : "s"}</option>)}</select></label>
          <label>Sort<select value={sort} onChange={e => { setSort(e.target.value); setPage(1); }}><option value="recent">Most recent</option><option value="verified">Verified first</option><option value="high">Highest rated</option><option value="low">Lowest rated</option></select></label></div>}

        {data?.items.length ? <ul className="prv-list">{data.items.map(r => <li key={r.id}>
          <header><span className="prv-avatar" aria-hidden="true">{initials(r.author)}</span><span><strong>{r.author}</strong><small>{formatDate(r.created_at)}{r.updated_at && r.updated_at.slice(0, 10) !== r.created_at.slice(0, 10) ? " · edited" : ""}</small></span>{r.verified && <span className="prv-verified"><BadgeCheck aria-hidden="true"/>Verified purchase</span>}</header>
          <Stars value={r.rating}/>{r.title && <h3>{r.title}</h3>}{r.body && r.body.split(/\n\s*\n/).map((p, i) => <p key={i}>{p}</p>)}</li>)}</ul>
          : count > 0 ? <p className="prv-muted">No reviews match this filter.</p> : !writing && <div className="prv-empty"><MessageSquareText aria-hidden="true"/><p>No reviews yet. Reviews from other hotels, restaurants and cafés will appear here.</p></div>}
        {data && data.total > data.page_size && <div className="pagination"><button type="button" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page} of {Math.ceil(data.total / data.page_size)}</span><button type="button" disabled={page * data.page_size >= data.total} onClick={() => setPage(page + 1)}>Next</button></div>}
      </div>
    </div>
  </section>;
}
