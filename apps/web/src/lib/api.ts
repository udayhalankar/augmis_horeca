import { createApiClient } from "@nexahoreca/api-client";

async function refreshSession() {
  const refresh = async () => {
    const response = await fetch("/api/auth/refresh", { method: "POST" });
    return response.ok;
  };
  // Serialize refresh across tabs so a rotated refresh token is never replayed.
  if (typeof navigator !== "undefined" && navigator.locks) {
    return navigator.locks.request("nexahoreca-session-refresh", async () => {
      const current = await fetch("/api/auth/me", { cache: "no-store" });
      return current.ok || refresh();
    });
  }
  return refresh();
}

export const api = createApiClient({ baseUrl: "/api", refreshSession });
