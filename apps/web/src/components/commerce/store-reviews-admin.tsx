"use client";
/* Storefront › Products › Reviews: staff see every customer review and hide or restore it. */
import {useEffect, useState} from "react";
import Link from "next/link";
import {BadgeCheck, EyeOff, MessageSquareText, RotateCcw} from "lucide-react";
import {api} from "@/lib/api";
import {formatDate} from "@/lib/format";
import {ErrorMessage} from "@/components/masters/master-workspace";
import {Stars} from "./product-reviews";
import "./store-products.css";
import "./product-reviews.css";

type Row = {id: string; item_id: string; item_name: string; item_code: string; customer: string; author: string; rating: number; title: string; body: string; verified: boolean; status: "published" | "hidden"; moderation_note: string; created_at: string};
type Page = {items: Row[]; total: number; page: number; page_size: number};

export function StoreReviewsAdmin() {
  const [status, setStatus] = useState("all"); const [rating, setRating] = useState(""); const [page, setPage] = useState(1);
  const [data, setData] = useState<Page | null>(null); const [error, setError] = useState<unknown>(null); const [busy, setBusy] = useState(""); const [refresh, setRefresh] = useState(0);
  useEffect(() => { let live = true; void api.request<Page>(`/commerce/admin/reviews?${new URLSearchParams({status, page: String(page), ...(rating ? {rating} : {})})}`).then(r => { if (live) setData(r); }).catch(e => { if (live) setError(e); }); return () => { live = false; }; }, [status, rating, page, refresh]);
  async function moderate(r: Row, next: Row["status"]) {
    const note = next === "hidden" ? window.prompt("Reason for hiding (internal note, optional):", "") : "";
    if (note === null) return;
    setBusy(r.id); setError(null);
    try { await api.request(`/commerce/admin/reviews/${r.id}/status`, "POST", {status: next, note}); setRefresh(n => n + 1); } catch (e) { setError(e); } finally { setBusy(""); }
  }
  return <div className="spx-page">
    <Link className="spx-back" href="/commerce/products">← Store products</Link>
    <div className="page-heading"><div><p className="eyebrow">CUSTOMER E-COMMERCE</p><h1>Product reviews</h1><p className="muted">Reviews from signed-in business customers appear on product pages straight away. Hide anything abusive, off-topic or containing personal details.</p></div></div>
    <section className="spx">
      <div className="spx-bar">
        <div className="spx-chips" role="group" aria-label="Review status">{[["all", "All"], ["published", "Published"], ["hidden", "Hidden"]].map(([k, l]) => <button key={k} type="button" aria-pressed={status === k} onClick={() => { setStatus(k); setPage(1); }}>{l}</button>)}</div>
        <select aria-label="Rating" value={rating} onChange={e => { setRating(e.target.value); setPage(1); }}><option value="">All ratings</option>{[5, 4, 3, 2, 1].map(n => <option key={n} value={n}>{n} star{n === 1 ? "" : "s"}</option>)}</select>
      </div>
      <ErrorMessage error={error}/>
      <div className="table-scroll"><table className="spx-table">
        <thead><tr><th>Product</th><th>Rating</th><th>Review</th><th>Customer</th><th>Date</th><th>Status</th><th aria-label="Actions"/></tr></thead>
        <tbody>{data?.items.map(r => <tr key={r.id} className={r.status === "hidden" ? "is-inactive" : ""}>
          <td><strong>{r.item_name}</strong><br/><small className="muted">{r.item_code}</small></td>
          <td><Stars value={r.rating} size={14}/></td>
          <td style={{maxWidth: 420}}>{r.title && <strong>{r.title}</strong>}{r.body && <p style={{margin: "2px 0 0"}}>{r.body.length > 220 ? `${r.body.slice(0, 220)}…` : r.body}</p>}{!r.title && !r.body && <span className="muted">Rating only</span>}</td>
          <td>{r.customer}<br/><small className="muted">{r.author}{r.verified && <> · <BadgeCheck aria-hidden="true" style={{width: 12, height: 12, verticalAlign: "-2px"}}/> verified</>}</small></td>
          <td>{formatDate(r.created_at)}</td>
          <td>{r.status === "hidden" ? <span className="spx-state is-off" title={r.moderation_note}><EyeOff aria-hidden="true"/>Hidden</span> : <span className="spx-state is-live">Published</span>}</td>
          <td className="spx-actions">{r.status === "published" ? <button type="button" className="button-secondary" disabled={busy === r.id} onClick={() => void moderate(r, "hidden")}>Hide</button> : <button type="button" className="button-secondary" disabled={busy === r.id} onClick={() => void moderate(r, "published")}><RotateCcw aria-hidden="true" style={{width: 14, height: 14}}/>Restore</button>}</td>
        </tr>)}</tbody></table></div>
      {data?.items.length === 0 && <p className="spx-empty"><MessageSquareText aria-hidden="true"/>No reviews match.</p>}
      {data && data.total > data.page_size && <div className="pagination"><button disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page} of {Math.ceil(data.total / data.page_size)}</span><button disabled={page * data.page_size >= data.total} onClick={() => setPage(page + 1)}>Next</button></div>}
    </section>
  </div>;
}
