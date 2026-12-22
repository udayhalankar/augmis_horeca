"use client";
/* Frame for the BIDNET screens: heading, access check and a way back to BIDNET home. */
import Link from "next/link";
import type {ReactNode} from "react";
import {hasPermission} from "@nexahoreca/shared";
import {useSession} from "@/components/session-provider";
import "./bidnet.css";

export function BidnetPage({title, intro, side = "buyer", children, back = true}: {title: string; intro: string; side?: "buyer" | "supplier"; children: ReactNode; back?: boolean}) {
  const {user} = useSession();
  const need = side === "supplier" ? "auctions.bid" : "auctions.view";
  if (user && !hasPermission(user.permissions, need)) return <section className="panel"><h1>BIDNET</h1><p>You do not have access to this BIDNET page.</p></section>;
  return <div className="bn">
    {back && <Link className="bn-back" href={side === "supplier" ? "/bidnet/supplier" : "/bidnet"}>← BIDNET home</Link>}
    <div className="page-heading"><div><p className="eyebrow">BIDNET{side === "supplier" ? " · SUPPLIER" : ""}</p><h1>{title}</h1><p className="muted">{intro}</p></div></div>
    {children}
  </div>;
}
