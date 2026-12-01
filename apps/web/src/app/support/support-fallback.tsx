"use client";
/* /support when several storefronts are open: send a signed-in business customer to complaints & returns in their own store. */
import {useEffect, useState} from "react";
import Link from "next/link";
import {useRouter} from "next/navigation";
import {api} from "@/lib/api";

export function SupportFallback() {
  const router = useRouter(); const [state, setState] = useState<"loading" | "guest" | "staff">("loading");
  useEffect(() => {
    let live = true;
    void api.me().then(async (user) => {
      if (!user.permissions.includes("commerce.customer")) { if (live) setState("staff"); return; }
      const me = await api.portalMe(); if (live) router.replace(`/shop/${me.store.slug}/support`);
    }).catch(() => { if (live) setState("guest"); });
    return () => { live = false; };
  }, [router]);
  return <main className="workspace-content"><section className="panel">
    <h1>Complaints &amp; returns</h1>
    {state === "loading" && <p role="status">Opening your storefront…</p>}
    {state === "guest" && <><p>Open your business storefront and sign in to register or follow a complaint. You can also use the private tracking link in your complaint confirmation email.</p><Link className="button-primary" href="/shop">Find your storefront</Link></>}
    {state === "staff" && <><p>Customer cases are handled in the Customer Service workspace.</p><Link className="button-primary" href="/service">Open Customer Service</Link></>}
  </section></main>;
}
