"use client";
/* The Staff app's home: what needs this person today, for their roles, as large tiles. The full menu stays behind the menu button. */
import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { Bell, BriefcaseBusiness, CheckSquare, ClipboardList, FileText, Gauge, Headset, IndianRupee, Package, ScanLine, ShoppingCart, Truck, Users } from "lucide-react";
import { hasPermission } from "@nexahoreca/shared";
import { api } from "@/lib/api";
import { useSession } from "@/components/session-provider";
import "./staff-home.css";

type Counts = { approvals?: number; tasks?: number; overdue?: number; unread?: number; runs?: number };
const today = () => new Date().toLocaleDateString("en-CA");

function Tile({ href, icon, title, text, count, tone, urgent }: { href: string; icon: ReactNode; title: string; text: string; count?: number; tone: string; urgent?: boolean }) {
  return <Link href={href} className={`sh-tile tone-${tone}`}>
    <span className="sh-icon" aria-hidden="true">{icon}</span>
    <span className="sh-text"><strong>{title}</strong><small>{text}</small></span>
    {count !== undefined && count > 0 && <span className={`sh-count${urgent ? " is-urgent" : ""}`} aria-label={`${count} waiting`}>{count > 99 ? "99+" : count}</span>}
  </Link>;
}

export function StaffHome() {
  const { user } = useSession();
  const [counts, setCounts] = useState<Counts>({});
  const can = (permission: string) => !!user && hasPermission(user.permissions, permission);
  useEffect(() => {
    if (!user) return;
    let live = true;
    const set = (part: Counts) => { if (live) setCounts((c) => ({ ...c, ...part })); };
    const p = user.permissions;
    const load = () => {
      void api.request<{ count: number }>("/work/unread-count").then((r) => set({ unread: r.count })).catch(() => undefined);
      if (p.includes("approvals.view")) void api.request<{ my_inbox: number }>("/approvals/dashboard").then((r) => set({ approvals: Number(r.my_inbox) || 0 })).catch(() => undefined);
      if (p.includes("work.view")) void api.request<{ my_tasks: number; overdue: number }>("/work/dashboard").then((r) => set({ tasks: r.my_tasks, overdue: r.overdue })).catch(() => undefined);
      if (p.includes("logistics.view")) void api.request<{ total: number }>(`/logistics/runs?page=1&day=${today()}`).then((r) => set({ runs: r.total })).catch(() => undefined);
    };
    load(); const timer = setInterval(load, 60000);
    return () => { live = false; clearInterval(timer); };
  }, [user]);
  if (!user) return null;
  const hour = new Date().getHours();
  const hello = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  const driver = can("logistics.view") && !can("logistics.all.view");
  return <div className="sh-page">
    <header className="sh-head"><p className="eyebrow">{user.company_name}</p><h1>{hello}, {user.full_name.split(" ")[0]}</h1>
      <p className="muted">{new Date().toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" })}</p></header>

    <section aria-label="Needs you" className="sh-grid">
      {can("approvals.view") && <Tile href="/approvals" icon={<CheckSquare />} title="Approvals" text={counts.approvals ? "Waiting for your decision" : "Nothing waiting"} count={counts.approvals} tone="green" urgent />}
      {can("work.view") && <Tile href="/work" icon={<ClipboardList />} title="My tasks" text={counts.overdue ? `${counts.overdue} overdue` : "Tasks and exceptions"} count={counts.tasks} tone="violet" urgent={!!counts.overdue} />}
      <Tile href="/work?tab=notifications" icon={<Bell />} title="Notifications" text={counts.unread ? "Unread updates" : "You are up to date"} count={counts.unread} tone="amber" />
      {can("logistics.view") && <Tile href="/logistics" icon={<Truck />} title={driver ? "My deliveries" : "Deliveries"} text={counts.runs ? `${counts.runs} route${counts.runs === 1 ? "" : "s"} today` : "No routes today"} count={counts.runs} tone="sky" />}
      {can("wms.view") && <Tile href="/m/scan" icon={<ScanLine />} title="Scan a barcode" text="Find a product and its stock" tone="teal" />}
      {can("wms.view") && <Tile href="/wms" icon={<Package />} title="Warehouse" text="Receive, pick, put away, count" tone="teal" />}
    </section>

    <section aria-label="Your work" className="sh-grid is-small">
      {can("owner.view") && <Tile href="/control-tower" icon={<Gauge />} title="Control Tower" text="Today across the business" tone="navy" />}
      {can("crm.view") && <Tile href="/crm" icon={<Users />} title="Sales CRM" text="Customers, visits, follow-ups" tone="rose" />}
      {can("sales.view") && <Tile href="/sales" icon={<ShoppingCart />} title="Sales orders" text="Take and track orders" tone="rose" />}
      {can("srm.view") && can("srm.internal") && <Tile href="/procurement/purchasing" icon={<BriefcaseBusiness />} title="Procurement" text="Requisitions, POs, quotes" tone="amber" />}
      {can("finance.view") && <Tile href="/finance" icon={<IndianRupee />} title="Finance" text="Receivables and payments" tone="green" />}
      {can("service.view") && <Tile href="/service" icon={<Headset />} title="Customer service" text="Tickets and complaints" tone="violet" />}
      {can("documents.view") && <Tile href="/documents" icon={<FileText />} title="Documents" text="Invoices, POs, delivery notes" tone="navy" />}
    </section>
    <p className="muted sh-more">Everything else is in the menu (☰, top left).</p>
  </div>;
}
