"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import {
  Activity, BadgeCheck, Building2, ChartColumn, ChevronDown, ChevronRight, CircleCheckBig, ClipboardList, Contact, Database, FileSearch,
  FileText, Gauge, Gavel, Handshake, Headset, History, IndianRupee, Landmark, LayoutDashboard, ListTodo, LogOut, Menu, Palette, PanelLeftClose,
  PanelLeftOpen, Radar, Radio, ReceiptText, Search, Settings, Shield, ShieldCheck, Store, Truck, Upload, Users, Warehouse, Zap, type LucideIcon,
  MapPinned,
  Waypoints,
  Factory,
  Scale,
  MessagesSquare,
  Workflow,
} from "lucide-react";
import { NotificationLink } from "./work/notification-link";
import { BUSINESS_NAVIGATION, hasPermission, visibleModules } from "@nexahoreca/shared";
import { useSession } from "./session-provider";
import { observeReadableText } from "@/lib/readable-text";
import { api } from "@/lib/api";

/** Presentation for navigation entries: icon per destination, colour per business area. */
const ICONS: Record<string, LucideIcon> = {
  dashboard: LayoutDashboard, owner: Gauge, reports: ChartColumn, operations: Activity, crm: Contact, pricing: IndianRupee,
  sales: ReceiptText, commerce: Store, onboarding: BadgeCheck, sourcing: FileSearch, auctions: Gavel, "auction-board": Radio, bidnet: LayoutDashboard, "bidnet-evaluation": Scale, "bidnet-contracts": FileText, "bidnet-disputes": MessagesSquare, "bidnet-approval-chains": Workflow, "bidnet-team": Users, "bidnet-supplier": Store, srm: ClipboardList,
  wms: Warehouse, logistics: Truck, finance: Landmark, masters: Database, service: Headset, approvals: CircleCheckBig,
  work: ListTodo, documents: FileText, users: Users, organisation: Building2, roles: ShieldCheck, admin: Settings,
  migration: Upload, "market-data": MapPinned, places: Store, territories: Waypoints, events: Zap, audit: History, "design-system": Palette, "ai-agents": Radar, "supplier-finder": Factory, reclaim: Handshake, "reclaim-accounts": BadgeCheck, "reclaim-cases": ClipboardList,
};
const HUES: Record<string, [string, string]> = {
  "Enterprise / Control Tower": ["var(--sky-500)", "var(--sky-50)"],
  "Sales / O2C": ["var(--violet-500)", "var(--violet-50)"],
  "Supply Chain": ["var(--amber-500)", "var(--amber-50)"],
  "Finance": ["var(--green-500)", "var(--green-50)"],
  "Master Data": ["var(--brand-400)", "var(--brand-50)"],
  "Customer Service": ["var(--pink-500)", "var(--pink-50)"],
  "Approvals": ["var(--blue-500)", "var(--blue-50)"],
  "Tasks & Documents": ["var(--orange-500)", "var(--orange-50)"],
  "SevaSutra": ["var(--violet-500)", "var(--violet-50)"],
  "Business Intelligence": ["var(--sky-500)", "var(--sky-50)"],
  "Administration": ["var(--gray-400)", "var(--gray-100)"],
};
function ToReclaimPortal() {
  const router = useRouter();
  useEffect(() => { router.replace("/reclaim-portal"); }, [router]);
  return <main className="centered"><p>Opening SevaSutra…</p></main>;
}

const DEFAULT_GROUP = "Enterprise / Control Tower";
const SHORT_GROUP: Record<string, string> = { "Enterprise / Control Tower": "Enterprise", "Sales / O2C": "Sales", "Business Intelligence": "BI" };

function readStored<T>(key: string, fallback: T): T {
  if (typeof window === "undefined") return fallback;
  try { const raw = window.localStorage.getItem(key); return raw ? JSON.parse(raw) as T : fallback; } catch { return fallback; }
}
function store(key: string, value: unknown) {
  try { window.localStorage.setItem(key, JSON.stringify(value)); } catch { /* storage unavailable: preference is per-visit */ }
}

type NavItem = { id: string; name: string; icon: string; href: string };

function NavIcon({ id }: { id: string }) {
  const Glyph = ICONS[id] || LayoutDashboard;
  return <Glyph aria-hidden="true" />;
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, loading, error, reload, logout } = useSession();
  const pathname = usePathname();
  const [menuOpen, setMenuOpen] = useState(false);
  const [approvalCount, setApprovalCount] = useState(0);
  useEffect(() => {
    if (!user) return;
    let live = true;
    const load = () => void api.request<{my_inbox: number}>("/approvals/dashboard").then(r => { if (live) setApprovalCount(Number(r.my_inbox) || 0); }).catch(() => undefined);
    load(); const timer = setInterval(load, 60000);
    return () => { live = false; clearInterval(timer); };
  }, [user, pathname]);
  const [collapsed, setCollapsed] = useState(() => readStored("nx.sidebar.collapsed", false));
  // menu sections work as an accordion: one open at a time, Control Tower to begin with
  const [openGroup, setOpenGroup] = useState<string | null>(DEFAULT_GROUP);
  const [accountOpen, setAccountOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const account = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const key = (event: KeyboardEvent) => { if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") { event.preventDefault(); setPaletteOpen(true); } };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  useEffect(() => {
    if (!accountOpen) return;
    const close = (event: MouseEvent | KeyboardEvent) => {
      if (event instanceof KeyboardEvent ? event.key === "Escape" : !account.current?.contains(event.target as Node)) setAccountOpen(false);
    };
    document.addEventListener("mousedown", close); document.addEventListener("keydown", close);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", close); };
  }, [accountOpen]);

  if (loading) return <main className="centered"><div className="loading-dot" /><p>Opening your workspace…</p></main>;
  if (error) return <main className="centered"><h1>Workspace unavailable</h1><p role="alert">{error}</p><button className="button-primary" onClick={() => void reload()}>Try again</button></main>;
  if (!user) return <main className="centered"><p>Taking you to sign in…</p></main>;
  // Outside RECLAIM users have their own portal; the API refuses them everything in this workspace.
  if (user.permissions.includes("reclaim.portal")) return <ToReclaimPortal />;

  const items: NavItem[] = [
    { id: "dashboard", name: "Overview", icon: "▦", href: "/dashboard" },
    { id: "phone-home", name: "Home", icon: "⌂", href: "/m" },   // the Staff app's home; not in the menu
    ...(hasPermission(user.permissions, "wms.view") ? [{ id: "scan", name: "Scan a barcode", icon: "▥", href: "/m/scan" }] : []),
    ...(hasPermission(user.permissions, "bi.access") ? [{ id: "market-data", name: "Market data", icon: "⌖", href: "/crm/market-data" }, { id: "places", name: "Places", icon: "⌂", href: "/crm/places" }, { id: "territories", name: "Territory planner", icon: "◫", href: "/crm/territories" }] : []),
    ...(hasPermission(user.permissions, "migration.view") ? [{ id: "migration", name: "Data migration", icon: "⇥", href: "/migration" }] : []),
    ...(hasPermission(user.permissions, "onboarding.view") ? [{ id: "onboarding", name: "Supplier onboarding", icon: "✓", href: "/onboarding" }] : []),
    ...visibleModules(user.permissions).map((item) => ({ ...item, href: item.id === "operations" ? "/operations" : item.id === "reports" ? "/reports" : item.id === "owner" ? "/control-tower" : item.id === "srm" ? (user.permissions.includes("srm.portal") ? "/supplier" : "/procurement/purchasing") : item.id === "documents" ? "/documents" : item.id === "work" ? "/work" : item.id === "approvals" ? "/approvals" : item.id === "service" ? "/service" : item.id === "finance" ? "/finance" : item.id === "logistics" ? "/logistics" : item.id === "wms" ? "/wms" : item.id === "masters" ? "/masters" : item.id === "crm" ? "/crm" : item.id === "commerce" ? "/commerce" : item.id === "sales" ? "/sales" : "/control-tower" })),
    ...(hasPermission(user.permissions, "srm.internal") ? [{ id: "sourcing", name: "RFQs & supplier offers", icon: "◇", href: "/procurement/sourcing" }] : []),
    ...(hasPermission(user.permissions, "commerce.view") && hasPermission(user.permissions, "masters.products.view") ? [{ id: "store-products", name: "Store products", icon: "▤", href: "/commerce/products" }] : []),
    ...(hasPermission(user.permissions, "masters.products.approve") ? [{ id: "product-approvals", name: "Product approvals", icon: "✓", href: "/commerce/products/approvals" }] : []),
    ...(hasPermission(user.permissions, "pricing.view") ? [{ id: "pricing", name: "Pricing & commercial", icon: "₹", href: "/pricing" }] : []),
    ...(hasPermission(user.permissions, "auctions.view") ? [{ id: "bidnet", name: "BIDNET home", icon: "◆", href: "/bidnet" }] : []),
    ...(hasPermission(user.permissions, "auctions.view") ? [{ id: "auctions", name: "Reverse auctions", icon: "⇣", href: "/auctions" }] : []),
    ...(hasPermission(user.permissions, "auctions.view") ? [
      { id: "bidnet-evaluation", name: "Supplier comparison", icon: "⚖", href: "/bidnet/evaluation" },
      { id: "bidnet-contracts", name: "POs & contracts", icon: "▤", href: "/bidnet/contracts" },
      { id: "bidnet-disputes", name: "Disputes & clarifications", icon: "?", href: "/bidnet/disputes" },
      { id: "bidnet-approval-chains", name: "Approval chains", icon: "⇉", href: "/bidnet/approval-chains" },
      { id: "bidnet-team", name: "Team & roles", icon: "☺", href: "/bidnet/team" },
      { id: "bidnet-rules", name: "Sourcing rules", icon: "§", href: "/bidnet/rules" },
    ] : []),
    ...(hasPermission(user.permissions, "auctions.bid") && hasPermission(user.permissions, "srm.portal") ? [{ id: "bidnet-supplier", name: "BIDNET", icon: "◎", href: "/bidnet/supplier" }] : []),
    ...(hasPermission(user.permissions, "auctions.view") || hasPermission(user.permissions, "auctions.bid") ? [{ id: "auction-board", name: "Auction board", icon: "◉", href: "/auction-board" }] : []),
    ...(hasPermission(user.permissions, "platform.users.view") ? [{ id: "users", name: "Users", icon: "◉", href: "/admin/users" }] : []),
    ...(hasPermission(user.permissions, "platform.users.view") ? [{ id: "organisation", name: "Organisation", icon: "▣", href: "/admin/organisation" }] : []),
    ...(hasPermission(user.permissions, "platform.roles.view") ? [{ id: "roles", name: "Roles & permissions", icon: "◇", href: "/admin/roles" }] : []),
    ...(hasPermission(user.permissions, "platform.settings.view") || hasPermission(user.permissions, "platform.sequences.view") ? [{ id: "admin", name: "Administration", icon: "⚙", href: "/admin" }] : []),
    ...(hasPermission(user.permissions, "reclaim.view") ? [{ id: "reclaim-cases", name: "SevaSutra requests", icon: "R", href: "/reclaim/cases" }, { id: "reclaim-accounts", name: "SevaSutra accounts", icon: "R", href: "/reclaim/accounts" }, { id: "reclaim-disputes", name: "SevaSutra disputes", icon: "R", href: "/reclaim/disputes" }, { id: "reclaim", name: "SevaSutra setup", icon: "R", href: "/reclaim" }] : []),
    ...(hasPermission(user.permissions, "reclaim.arbitrate") ? [{ id: "reclaim-arbitration", name: "My disputes to decide", icon: "⚖", href: "/reclaim/arbitration" }] : []),
    ...(hasPermission(user.permissions, "events.view") ? [{ id: "events", name: "Business events", icon: "⇄", href: "/events" }] : []),
    ...(hasPermission(user.permissions, "bi.access") ? [{ id: "supplier-finder", name: "Supplier finder", icon: "◉", href: "/admin/agents/supplier-finder" }, { id: "ai-agents", name: "AI agents", icon: "◎", href: "/admin/agents" }] : []),
    ...(hasPermission(user.permissions, "platform.audit.view") ? [{ id: "audit", name: "Audit history", icon: "↺", href: "/admin/audit" }] : []),
    ...(hasPermission(user.permissions, "platform.settings.view") ? [{ id: "design-system", name: "Component guide", icon: "▤", href: "/design-system" }] : []),
  ];
  const currentItem = items.filter((item) => item.href === pathname || pathname.startsWith(`${item.href}/`)).sort((a, b) => b.href.length - a.href.length)[0];
  const current = currentItem?.name || "Workspace";
  const groupOf = (id: string) => BUSINESS_NAVIGATION.find((group) => (group.ids as readonly string[]).includes(id))?.label;
  const currentGroup = currentItem ? groupOf(currentItem.id) : undefined;
  const hue = (group?: string) => { const [color, soft] = HUES[group || ""] || ["var(--brand-500)", "var(--brand-50)"]; return { "--nav-hue": color, "--crumb-hue": color, "--crumb-soft": soft } as CSSProperties; };
  const externalPortal = user.permissions.includes("srm.portal") && !user.permissions.includes("srm.internal") || user.permissions.includes("commerce.customer") && !user.permissions.includes("commerce.manage");
  const toggleCollapsed = () => { const next = !collapsed; setCollapsed(next); store("nx.sidebar.collapsed", next); };
  const toggleGroup = (label: string) => setOpenGroup((open) => open === label ? null : label);
  const quick = ["dashboard", "work", "approvals", "sales", "srm", "finance"].map((id) => items.find((item) => item.id === id)).filter((item): item is NavItem => !!item).slice(0, 3);
  const roles = user.roles.map((role) => role.replaceAll("_", " ")).join(", ");

  const renderLink = (link: NavItem, group?: string) => <Link key={link.id} href={link.href} className={currentItem?.id === link.id ? "active" : ""} aria-current={currentItem?.id === link.id ? "page" : undefined} title={collapsed ? link.name : undefined} style={hue(group)} onClick={() => setMenuOpen(false)}>
    <span className="nx-nav-icon"><NavIcon id={link.id} /></span><span className="nx-nav-label">{link.name}</span>{link.id === "approvals" && approvalCount > 0 && <span className="nx-nav-count" aria-label={`${approvalCount} waiting for you`}>{approvalCount > 99 ? "99+" : approvalCount}</span>}
  </Link>;

  return <div className={`app-frame${collapsed ? " is-collapsed" : ""}`}>
    <aside className={`sidebar ${menuOpen ? "is-open" : ""}`}>
      <div className="nx-sidebar-head">
        <Link href="/dashboard" className="nx-logo" aria-label="NexaHORECA home"><span className="nx-logo-mark">N</span><span className="nx-logo-text">Nexa<span>HORECA</span></span></Link>
        <button type="button" className="nx-icon-button nx-collapse" onClick={toggleCollapsed} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} title={collapsed ? "Expand sidebar" : "Collapse sidebar"}>{collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}</button>
      </div>
      <div className="nx-company" title={user.company_name}><span className="nx-company-avatar" aria-hidden="true">{user.company_name.charAt(0)}</span><div><strong>{user.company_name}</strong><small>Business workspace</small></div></div>
      <button type="button" className="nx-search" onClick={() => setPaletteOpen(true)} aria-label="Go to a page"><Search aria-hidden="true" /><span>Go to…</span><kbd>Ctrl K</kbd></button>
      <nav aria-label="Main navigation">{BUSINESS_NAVIGATION.map((group) => {
        const links = items.filter((item) => (group.ids as readonly string[]).includes(item.id)); if (!links.length) return null;
        if (externalPortal) return links.map((link) => renderLink(link, group.label));
        const open = collapsed || openGroup === group.label;   // icon-only sidebar shows every icon
        const label = group.label === "Supply Chain" ? "Supply Chain" : group.label;
        return <section key={group.label} aria-label={label} className={`nx-group${group.label === currentGroup ? " is-current" : ""}`}>
          <button type="button" className="nx-group-toggle" aria-expanded={open} onClick={() => toggleGroup(group.label)}>{group.label}<ChevronDown aria-hidden="true" /></button>
          <div className="nx-group-items" hidden={!open}>
            {"children" in group ? group.children.map((child) => {
              const nested = links.filter((link) => (child.ids as readonly string[]).includes(link.id));
              return nested.length ? <section key={child.label} aria-label={child.label}><p className="nx-subgroup-label">{child.label}</p>{nested.map((link) => renderLink(link, group.label))}</section> : null;
            }) : links.map((link) => renderLink(link, group.label))}
          </div>
        </section>;
      })}
      </nav>
      <div className="sidebar-footer" title="Connected workspace"><span className="status-dot" /> <span>Connected</span></div>
    </aside>
    {menuOpen && <button className="menu-backdrop" aria-label="Close navigation" onClick={() => setMenuOpen(false)} />}
    <div className="workspace">
      <header className="topbar">
        <div className="topbar-title" style={hue(currentGroup)}>
          <button className="menu-toggle" aria-label="Toggle navigation" aria-expanded={menuOpen} onClick={() => setMenuOpen(!menuOpen)}><Menu aria-hidden="true" /></button>
          {currentItem && <span className="nx-crumb-icon" aria-hidden="true"><NavIcon id={currentItem.id} /></span>}
          {currentGroup && <><span className="nx-crumb-group">{SHORT_GROUP[currentGroup] || currentGroup}</span><span className="breadcrumb-separator" aria-hidden="true"><ChevronRight /></span></>}
          <strong>{current}</strong>
        </div>
        <div className="account">
          <button type="button" className="nx-topbar-search" onClick={() => setPaletteOpen(true)} aria-label="Search pages"><Search aria-hidden="true" /><span>Search pages…</span><kbd className="nx-kbd">Ctrl K</kbd></button>
          {user.permissions.includes("work.view") && <NotificationLink key={user.id} />}
          <div className="nx-account" ref={account}>
            <button type="button" className="nx-account-trigger" aria-haspopup="menu" aria-expanded={accountOpen} aria-label={`Account menu for ${user.full_name}`} onClick={() => setAccountOpen(!accountOpen)}>
              <span className="avatar" aria-hidden="true">{user.full_name.charAt(0)}</span>
              <div><strong>{user.full_name}</strong><small>{roles}</small></div>
              <ChevronDown aria-hidden="true" />
            </button>
            {accountOpen && <div className="nx-menu" role="menu" aria-label="Account">
              <div className="nx-menu-head"><strong>{user.full_name}</strong><small>{roles}</small></div>
              <Link href="/admin/security" role="menuitem" onClick={() => setAccountOpen(false)}><Shield aria-hidden="true" />Security</Link>
              <button type="button" role="menuitem" className="nx-menu-danger" onClick={() => void logout()}><LogOut aria-hidden="true" />Sign out</button>
            </div>}
          </div>
        </div>
      </header>
      <ReadableMain>{children}</ReadableMain>
      <nav className="mobile-nav" aria-label="Quick navigation">{quick.map((item) => <Link key={item.id} href={item.href} className={currentItem?.id === item.id ? "active" : ""}><NavIcon id={item.id} />{item.name}</Link>)}<button onClick={() => setMenuOpen(!menuOpen)}><Menu aria-hidden="true" />More</button></nav>
    </div>
    {paletteOpen && <CommandPalette items={items} groupOf={groupOf} hue={hue} onClose={() => setPaletteOpen(false)} />}
  </div>;
}

/** Workspace content area. Raw API values in text (decimals, INR amounts, timestamps) are shown readably. */
function ReadableMain({ children }: { children: React.ReactNode }) {
  const main = useRef<HTMLElement>(null);
  useEffect(() => (main.current ? observeReadableText(main.current) : undefined), []);
  return <main ref={main} className="main-content">{children}</main>;
}

/** Ctrl/⌘ K: jump to any page the user can open. */
function CommandPalette({ items, groupOf, hue, onClose }: { items: NavItem[]; groupOf: (id: string) => string | undefined; hue: (group?: string) => CSSProperties; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const matches = useMemo(() => { const q = query.trim().toLowerCase(); return items.filter((item) => !q || item.name.toLowerCase().includes(q) || (groupOf(item.id) || "").toLowerCase().includes(q)); }, [items, query, groupOf]);
  useEffect(() => { const element = dialog.current; element?.showModal(); return () => element?.close(); }, []);
  const go = (item?: NavItem) => { if (!item) return; onClose(); router.push(item.href); };
  return <dialog ref={dialog} className="nx-palette" aria-label="Go to a page" onCancel={(event) => { event.preventDefault(); onClose(); }} onClick={(event) => { if (event.target === dialog.current) onClose(); }}>
    <div className="nx-palette-input"><Search aria-hidden="true" /><input autoFocus aria-label="Search pages" placeholder="Search pages…" value={query} onChange={(event) => { setQuery(event.target.value); setActive(0); }}
      onKeyDown={(event) => { if (event.key === "ArrowDown") { event.preventDefault(); setActive((active + 1) % Math.max(1, matches.length)); } if (event.key === "ArrowUp") { event.preventDefault(); setActive((active - 1 + matches.length) % Math.max(1, matches.length)); } if (event.key === "Enter") { event.preventDefault(); go(matches[active]); } }} /></div>
    {matches.length ? <ul>{matches.map((item, index) => <li key={item.id}><a href={item.href} data-active={index === active} style={hue(groupOf(item.id))} onMouseEnter={() => setActive(index)} onClick={(event) => { event.preventDefault(); go(item); }}><span className="nx-nav-icon"><NavIcon id={item.id} /></span>{item.name}<small>{groupOf(item.id)}</small></a></li>)}</ul> : <p>No pages match “{query}”.</p>}
  </dialog>;
}
