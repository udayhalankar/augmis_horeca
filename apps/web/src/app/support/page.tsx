import { redirect } from "next/navigation";
import { publicGet } from "@/lib/server-api";
import { SupportFallback } from "./support-fallback";

/** Complaints & returns live inside the storefront (header, cart, account menu). Old /support links forward there. */
export default async function Support() {
  const stores = await publicGet<{ slug: string; title: string }[]>("public/stores", 60);
  if (stores?.length === 1) redirect(`/shop/${stores[0].slug}/support`);
  return <SupportFallback />;
}
