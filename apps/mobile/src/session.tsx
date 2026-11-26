import { createContext, useContext, useEffect, useState } from "react";
import { Platform } from "react-native";
import * as SecureStore from "expo-secure-store";
import { ApiError, createApiClient, type TokenPair, type UserInfo } from "@nexahoreca/api-client";

export const API_URL = (process.env.EXPO_PUBLIC_API_URL || (Platform.OS === "android" ? "http://10.0.2.2:9001/api/v1" : "http://127.0.0.1:9001/api/v1")).replace(/\/$/, "");
const STORAGE_KEY = "nexahoreca.session.v1";
type StoredSession = { refreshToken: string; user: UserInfo };
let accessToken: string | null = null;
let snapshot: UserInfo | null = null;
let refreshing: Promise<boolean> | null = null;
const listeners = new Set<(user: UserInfo | null) => void>();
const publish = (user: UserInfo | null) => { snapshot = user; listeners.forEach((listener) => listener(user)); };

async function persist(pair: TokenPair) {
  await SecureStore.setItemAsync(STORAGE_KEY, JSON.stringify({ refreshToken: pair.refresh_token, user: pair.user }),
    { keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY });
  accessToken = pair.access_token;
  publish(pair.user);
}

async function refresh() {
  const stored = await SecureStore.getItemAsync(STORAGE_KEY);
  if (!stored) return false;
  const session = JSON.parse(stored) as StoredSession;
  let response: Response;
  try {
    response = await fetch(`${API_URL}/auth/refresh`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: session.refreshToken }), signal: AbortSignal.timeout(15000) });
  } catch { throw new ApiError(0, "network_unavailable", "Offline. Your saved notes will sync when connected."); }
  if (response.status === 401) {
    await SecureStore.deleteItemAsync(STORAGE_KEY); accessToken = null; publish(null); return false;
  }
  if (!response.ok) throw new ApiError(response.status, "refresh_failed", "Cannot reconnect to NexaHORECA yet.");
  await persist(await response.json() as TokenPair);
  return true;
}

function refreshSession() {
  refreshing ??= refresh().finally(() => { refreshing = null; });
  return refreshing;
}

export const api = createApiClient({ baseUrl: API_URL, getAccessToken: () => accessToken, refreshSession });
type SessionContext = { user: UserInfo | null; loading: boolean; message: string; signIn: (email: string, password: string) => Promise<void>; signOut: () => Promise<void> };
const Context = createContext<SessionContext | null>(null);

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState(snapshot);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState("");
  useEffect(() => {
    listeners.add(setUser);
    let active = true;
    void (async () => {
      try {
        const saved = await SecureStore.getItemAsync(STORAGE_KEY);
        if (saved) {
          publish((JSON.parse(saved) as StoredSession).user);
          try { await refreshSession(); } catch (error) { if (active) setMessage(error instanceof Error ? error.message : "Offline."); }
        }
      } catch { if (active) setMessage("Secure session storage is unavailable. Use a native development build."); }
      finally { if (active) setLoading(false); }
    })();
    return () => { active = false; listeners.delete(setUser); };
  }, []);

  async function signIn(email: string, password: string) {
    await persist(await api.login(email.trim(), password, `NexaHORECA ${Platform.OS}`));
    setMessage("");
  }
  async function signOut() {
    const saved = await SecureStore.getItemAsync(STORAGE_KEY);
    let revoked = true;
    try {
      if (saved) {
        const session = JSON.parse(saved) as StoredSession;
        const response = await fetch(`${API_URL}/auth/logout`, { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ refresh_token: session.refreshToken }), signal: AbortSignal.timeout(10000) });
        revoked = response.ok;
      }
    } catch { revoked = false; }
    await SecureStore.deleteItemAsync(STORAGE_KEY);
    accessToken = null; publish(null);
    setMessage(revoked ? "" : "Signed out on this device. The server could not confirm session revocation.");
  }

  return <Context.Provider value={{ user, loading, message, signIn, signOut }}>{children}</Context.Provider>;
}

export function useSession() {
  const context = useContext(Context);
  if (!context) throw new Error("SessionProvider is required");
  return context;
}
