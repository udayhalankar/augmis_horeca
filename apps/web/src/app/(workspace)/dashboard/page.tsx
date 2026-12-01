"use client";
import {CardCarousel} from '@/components/ui/card-carousel';
import "@/components/charts/charts.css";

import Link from "next/link";
import { useEffect, useState } from "react";
import type { Overview } from "@nexahoreca/api-client";
import { hasPermission } from "@nexahoreca/shared";
import { api } from "@/lib/api";
import { useSession } from "@/components/session-provider";
import { SyncPanel } from "@/components/sync-panel";
import { DashboardInsights } from "@/components/dashboard/insights";

export default function Dashboard() {
  const { user } = useSession();
  const [overview, setOverview] = useState<Overview | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { let active = true; api.overview().then((data) => { if (active) setOverview(data); }).catch((error: Error) => { if (active) setError(error.message); }); return () => { active = false; }; }, []);
  return <><div className="page-heading"><div><p className="eyebrow">YOUR BUSINESS WORKSPACE</p><h1>Welcome, {user!.full_name.split(" ")[0]}.</h1><p className="muted">{user!.company_name} · what needs your attention today.</p></div><span className="badge success"><span className="status-dot" /> Foundation ready</span></div>{error && <p className="error-box" role="alert">{error}</p>}<DashboardInsights/><div className="section-heading"><div><p className="eyebrow">EXPLORE YOUR WORKSPACE</p><h2>Business modules</h2></div><span className="muted">{user!.roles.map((role) => role.replaceAll("_", " ")).join(", ")} access · managed by your administrator</span></div><CardCarousel className="module-grid" label="Business modules">{overview?.modules.map((module, index) => <Link className="module-card" key={module.id} href={module.id === "masters" ? "/masters" : `/modules/${module.id}`}><span className={`module-number tone-${index % 4}`}>{String(index + 1).padStart(2, "0")}</span><div><h3>{module.name}</h3><p>{module.description}</p></div><span className="card-arrow">↗</span></Link>)}</CardCarousel>{hasPermission(user!.permissions, "platform.sync.write") && <SyncPanel />}<section className="foundation-strip"><div><span className="status-dot" /><strong>Connected foundation</strong></div><span>Secure sessions</span><span>Role-based access</span><span>Shared business API</span></section></>;
}
