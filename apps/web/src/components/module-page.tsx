"use client";

import {DataTable} from '@/components/ui/data-table';
import { use, useEffect, useState } from "react";
import type { AuditInfo, ModuleInfo, RoleInfo, UserInfo } from "@nexahoreca/api-client";
import { api } from "@/lib/api";

type Content = { kind: "module"; value: ModuleInfo } | { kind: "users"; value: UserInfo[] } | { kind: "roles"; value: RoleInfo[] } | { kind: "audit"; value: AuditInfo[] };
export default function ModulePage({ params }: { params: Promise<{ module: string }> }) {
  const { module } = use(params);
  const [content, setContent] = useState<Content | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    const load = async (): Promise<Content> => {
      if (module === "users") return { kind: "users", value: await api.users() };
      if (module === "roles") return { kind: "roles", value: await api.roles() };
      if (module === "audit") return { kind: "audit", value: await api.audit() };
      return { kind: "module", value: await api.module(module) };
    };
    void load().then((data) => { if (active) { setContent(data); setError(""); } }).catch((error: Error) => { if (active) { setError(error.message); setContent(null); } });
    return () => { active = false; };
  }, [module]);
  if (error) return <section className="panel"><p className="eyebrow">ACCESS CHECK</p><h1>Unable to open this area</h1><p role="alert">{error}</p></section>;
  if (!content) return <p>Loading…</p>;
  if (content.kind === "module") return <><div className="page-heading"><div><p className="eyebrow">BUSINESS MODULE</p><h1>{content.value.name}</h1><p className="muted">{content.value.description}</p></div><span className="badge warning">Planned</span></div><section className="panel module-placeholder"><span className="placeholder-symbol">◫</span><h2>Your workspace is ready for this module.</h2><p>Access is configured. Transaction screens and business workflows will be delivered in the corresponding development milestone.</p><a href="/dashboard" className="button-secondary">Back to overview</a></section></>;
  const title = content.kind === "users" ? "Company users" : content.kind === "roles" ? "Roles & permissions" : "Audit history";
  return <><div className="page-heading"><div><p className="eyebrow">ADMINISTRATION</p><h1>{title}</h1><p className="muted">{content.kind === "roles" ? "Platform role definitions. Users receive these grants through their assigned roles." : "Records for your company."}</p></div><span className="badge">Read only</span></div><section className="panel table-panel"><DataTable>{content.kind === "users" && <><thead><tr><th>Name</th><th>Email</th><th>Roles</th></tr></thead><tbody>{content.value.map((user) => <tr key={user.id}><td>{user.full_name}</td><td>{user.email}</td><td>{user.roles.join(", ")}</td></tr>)}</tbody></>}{content.kind === "roles" && <><thead><tr><th>Role</th><th>Permissions</th></tr></thead><tbody>{content.value.map((role) => <tr key={role.code}><td><strong>{role.name}</strong><small>{role.code}</small></td><td><div className="permission-list">{role.permissions.map((permission) => <span className="badge" key={permission}>{permission}</span>)}</div></td></tr>)}</tbody></>}{content.kind === "audit" && <><thead><tr><th>When</th><th>Action</th><th>Request ID</th></tr></thead><tbody>{content.value.map((event) => <tr key={event.id}><td>{new Date(event.created_at).toLocaleString()}</td><td>{event.action}</td><td className="monospace">{event.request_id}</td></tr>)}</tbody></>}</DataTable></section></>;
}
