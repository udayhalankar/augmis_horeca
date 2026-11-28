"use client";

import Link from "next/link";
import {NotificationLink} from "./work/notification-link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { BUSINESS_NAVIGATION, hasPermission, visibleModules } from "@nexahoreca/shared";
import { useSession } from "./session-provider";

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, loading, error, reload, logout } = useSession();
  const pathname = usePathname();
  const [menuOpen, setMenuOpen] = useState(false);
  if (loading) return <main className="centered"><div className="loading-dot" /><p>Opening your workspace…</p></main>;
  if (error) return <main className="centered"><h1>Workspace unavailable</h1><p role="alert">{error}</p><button onClick={() => void reload()}>Try again</button></main>;
  if (!user) return <main className="centered"><p>Taking you to sign in…</p></main>;
  const items = [
    { id: "dashboard", name: "Overview", icon: "▦", href: "/dashboard" },
    ...(hasPermission(user.permissions, "migration.view") ? [{ id: "migration", name: "Data migration", icon: "⇥", href: "/migration" }] : []),
    ...(hasPermission(user.permissions, "onboarding.view") ? [{ id: "onboarding", name: "Supplier onboarding", icon: "✓", href: "/onboarding" }] : []),
    ...visibleModules(user.permissions).map((item) => ({ ...item, href: item.id === "operations" ? "/operations" : item.id === "reports" ? "/reports" : item.id === "owner" ? "/control-tower" : item.id === "srm" ? (user.permissions.includes("srm.portal") ? "/supplier" : "/procurement/purchasing") : item.id === "documents" ? "/documents" : item.id === "work" ? "/work" : item.id === "approvals" ? "/approvals" : item.id === "service" ? "/service" : item.id === "finance" ? "/finance" : item.id === "logistics" ? "/logistics" : item.id === "wms" ? "/wms" : item.id === "masters" ? "/masters" : item.id === "crm" ? "/crm" : item.id === "commerce" ? "/commerce" : item.id === "sales" ? "/sales" : "/control-tower" })),
    ...(hasPermission(user.permissions,"srm.internal") ? [{id:"sourcing",name:"RFQs & supplier offers",icon:"◇",href:"/procurement/sourcing"}]:[]),
    ...(hasPermission(user.permissions, "pricing.view") ? [{ id: "pricing", name: "Pricing & commercial", icon: "₹", href: "/pricing" }] : []),
    ...(hasPermission(user.permissions, "auctions.view") ? [{ id: "auctions", name: "Reverse auctions", icon: "⇣", href: "/auctions" }] : []),
    ...(hasPermission(user.permissions, "platform.users.view") ? [{ id: "users", name: "Users", icon: "◉", href: "/admin/users" }] : []),
    ...(hasPermission(user.permissions, "platform.users.view") ? [{ id: "organisation", name: "Organisation", icon: "🏢", href: "/admin/organisation" }] : []),
    ...(hasPermission(user.permissions, "platform.roles.view") ? [{ id: "roles", name: "Roles & permissions", icon: "◇", href: "/admin/roles" }] : []),
    ...(hasPermission(user.permissions, "platform.settings.view") || hasPermission(user.permissions, "platform.sequences.view") ? [{ id: "admin", name: "Administration", icon: "⚙", href: "/admin" }] : []),
    ...(hasPermission(user.permissions, "events.view") ? [{ id: "events", name: "Business events", icon: "⇄", href: "/events" }] : []),
    ...(hasPermission(user.permissions, "platform.audit.view") ? [{ id: "audit", name: "Audit history", icon: "↺", href: "/admin/audit" }] : []),
    ...(hasPermission(user.permissions, "platform.settings.view") ? [{ id: "design-system", name: "Component guide", icon: "▤", href: "/design-system" }] : []),
  ];
  const currentItem = items.filter((item) => item.href === pathname || pathname.startsWith(`${item.href}/`)).sort((a, b) => b.href.length - a.href.length)[0];
  const current = currentItem?.name || "Workspace";
  const externalPortal=user.permissions.includes("srm.portal")&&!user.permissions.includes("srm.internal")||user.permissions.includes("commerce.customer")&&!user.permissions.includes("commerce.manage");
  return <div className="app-frame">
    <aside className={`sidebar ${menuOpen ? "is-open" : ""}`}>
      <Link href="/dashboard" className="brand"><span className="brand-mark">N</span><span>Nexa<span className="brand-light">HORECA</span><small>BUSINESS WORKSPACE</small></span></Link>
      <div className="company-label">{user.company_name}<span>CONNECTED OPERATIONS</span></div>
      <nav aria-label="Main navigation">{BUSINESS_NAVIGATION.map(group=>{
       const links=items.filter(item=>(group.ids as readonly string[]).includes(item.id));if(!links.length)return null;
       const render=(link:typeof items[number])=><Link key={link.id} href={link.href} className={currentItem?.id===link.id?'active':''} onClick={()=>setMenuOpen(false)}><span aria-hidden="true">{link.icon}</span>{link.name}</Link>;
       if(externalPortal)return links.map(render);
       return <section key={group.label} aria-label={group.label==='Supply Chain'?'Supply Chain':group.label}><p className="sidebar-group-label">{group.label}</p>{'children'in group?group.children.map(child=>{const nested=links.filter(link=>(child.ids as readonly string[]).includes(link.id));return nested.length?<section key={child.label} aria-label={child.label}><p className="sidebar-group-label">{child.label}</p>{nested.map(render)}</section>:null;}):links.map(render)}</section>;
      })}
      </nav>
      <div className="sidebar-footer"><span className="status-dot" /> Connected workspace <small>Master data & administration</small></div>
    </aside>
    {menuOpen && <button className="menu-backdrop" aria-label="Close navigation" onClick={() => setMenuOpen(false)} />}
    <div className="workspace">
      <header className="topbar"><div className="topbar-title"><button className="menu-toggle" aria-label="Toggle navigation" aria-expanded={menuOpen} onClick={() => setMenuOpen(!menuOpen)}>☰</button><span>Workspace <span className="breadcrumb-separator">/</span> <strong>{current}</strong></span></div><div className="account">{user.permissions.includes("work.view")&&<NotificationLink key={user.id}/>}<span className="avatar">{user.full_name.charAt(0)}</span><div><strong>{user.full_name}</strong><small>{user.roles.map((role) => role.replaceAll("_", " ")).join(", ")}</small></div><Link href="/admin/security">Security</Link><button className="button-text" onClick={() => void logout()}>Sign out</button></div></header>
      <main className="main-content">{children}</main>
      <nav className="mobile-nav" aria-label="Quick navigation">{items.slice(0, 3).map((item) => <Link key={item.id} href={item.href} className={currentItem?.id === item.id ? "active" : ""}><span>{item.icon}</span>{item.name}</Link>)}<button onClick={() => setMenuOpen(!menuOpen)}><span>☰</span>More</button></nav>
    </div>
  </div>;
}








