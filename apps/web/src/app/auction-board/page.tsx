"use client";
import {useEffect, useState} from "react";
import Link from "next/link";
import {useRouter} from "next/navigation";
import {api} from "@/lib/api";

/** Menu entry point: forwards to the signed-in company's public auction board. */
export default function AuctionBoardRedirect() {
  const router = useRouter();
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    void api.request<{path: string}>("/auto-sourcing/board-link")
      .then(r => {if (live) router.replace(r.path);})
      .catch(e => {if (live) setError((e as Error).message);});
    return () => {live = false;};
  }, [router]);
  return <main className="centered">
    {error ? <><h1>Auction board unavailable</h1><p role="alert">{error}</p><Link className="button-secondary" href="/dashboard">Back to workspace</Link></> : <><div className="loading-dot"/><p>Opening the auction board…</p></>}
  </main>;
}
