"use client";
import { useEffect, useState } from "react";
import type { ModuleInfo } from "@nexahoreca/api-client";
import { api } from "@/lib/api";
import { useSession } from "@/components/session-provider";
import { PricingCalculator } from "./pricing-calculator";
import { ErrorMessage } from "@/components/masters/master-workspace";

export function CommercialModule({ module }: { module: "crm" | "sales" | "commerce" }) {
  const { user } = useSession();
  const [info, setInfo] = useState<ModuleInfo | null>(null);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => { let live = true; void api.module(module).then((data) => { if (live) setInfo(data); }).catch((e: unknown) => { if (live) setError(e); }); return () => { live = false; }; }, [module]);
  if (error) return <section className="panel"><h1>Unable to open this area</h1><ErrorMessage error={error} /></section>;
  if (!info) return <p>Loading…</p>;
  const canPrice = user?.permissions.includes("pricing.view");
  return <><div className="page-heading"><div><p className="eyebrow">BUSINESS MODULE</p><h1>{info.name}</h1><p className="muted">{info.description}</p></div><span className={`badge ${canPrice ? "success" : "warning"}`}>{canPrice ? "Shared pricing available" : "Planned"}</span></div>{canPrice && <PricingCalculator scope={module} />}<section className="panel" style={{ marginTop: 22 }}><h2>{canPrice ? "Commercial pricing is ready." : "Your workspace is ready."}</h2><p className="muted">{canPrice ? "Use price enquiry above to check customer pricing, discounts, tax and approval requirements. " : ""}The remaining {module === "crm" ? "CRM visit and opportunity" : module === "sales" ? "quotation and order processing" : "storefront and checkout"} workflows will be added in their development milestone.</p></section></>;
}
