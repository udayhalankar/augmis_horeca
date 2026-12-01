"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import type { UserInfo } from "@nexahoreca/api-client";
import { ApiError } from "@nexahoreca/api-client";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { queueStore } from "@/lib/queue";

type Session = { user: UserInfo | null; loading: boolean; error: string; reload: (background?: boolean) => Promise<void>; logout: () => Promise<void> };
const Context = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const router = useRouter();
  const loadUser = useCallback(() => api.me().then((current) => {
    setUser(current); setError("");
  }).catch((error: unknown) => {
      if (error instanceof ApiError && error.status === 401) router.replace(window.location.pathname.startsWith("/supplier") ? "/supplierlogin" : "/login");
      else setError(error instanceof Error ? error.message : "Cannot load your workspace.");
  }).finally(() => { setLoading(false); }), [router]);
  useEffect(() => { void loadUser(); }, [loadUser]);
  async function reload(background = false) { if (!background) setLoading(true); setError(""); await loadUser(); }

  async function logout() {
    const scope = user ? `${user.company_id}:${user.id}` : "";
    if (user) {
      const pending = await queueStore.list(scope).catch(() => []);
      if (pending.length && !window.confirm(`You have ${pending.length} unsynced note(s). Sign out and discard them?`)) return;
    }
    let response: Response;
    try { response = await fetch("/api/auth/logout", { method: "POST" }); }
    catch { setError("Connect to NexaHORECA to finish signing out securely, then try again."); return; }
    if (scope) await queueStore.clear(scope);
    const supplier = !!user?.permissions.includes("srm.portal") && !user.permissions.includes("srm.internal");
    setUser(null);
    if (!response.ok) {
      setError("Signed out on this browser. The server could not confirm session revocation.");
    }
    router.replace(supplier ? "/supplierlogin" : "/login");
  }

  return <Context.Provider value={{ user, loading, error, reload, logout }}>{children}</Context.Provider>;
}

export function useSession() {
  const context = useContext(Context);
  if (!context) throw new Error("SessionProvider is required");
  return context;
}
