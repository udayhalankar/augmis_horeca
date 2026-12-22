"use client";
/* Frame for the BIDNET preview screens: heading, a clear "sample data" banner and a way back to BIDNET home. */
import Link from "next/link";
import type {ReactNode} from "react";
import {FlaskConical} from "lucide-react";
import {hasPermission} from "@nexahoreca/shared";
import {useSession} from "@/components/session-provider";
import "./bidnet.css";

export function BidnetPage({title, intro, side, children, back = true}: {title: string; intro: string; side?: "buyer" | "supplier"; children: ReactNode; back?: boolean}) {
  const {user} = useSession();
  if (user && !hasPermission(user.permissions, "auctions.view")) return <section className="panel"><h1>BIDNET</h1><p>You do not have access to reverse auctions.</p></section>;
  return <div className="bn">
    {back && <Link className="bn-back" href="/bidnet">← BIDNET home</Link>}
    <div className="page-heading"><div><p className="eyebrow">BIDNET{side === "supplier" ? " · SUPPLIER VIEW" : ""}</p><h1>{title}</h1><p className="muted">{intro}</p></div></div>
    <p className="bn-preview" role="note"><FlaskConical aria-hidden="true"/><span><strong>Preview with sample data.</strong> Buttons work on this page only: nothing is saved, sent or approved.</span></p>
    {children}
  </div>;
}
