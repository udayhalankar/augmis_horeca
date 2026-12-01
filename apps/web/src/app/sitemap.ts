import type { MetadataRoute } from "next";
import { SITE_ORIGIN, publicGet } from "@/lib/server-api";

export const revalidate = 3600;

/** Every open storefront, its information pages and each product, bundle, group and configurable product page it shows. */
export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const data = await publicGet<{ stores: { slug: string; items: { key: string; updated_at: string }[] }[] }>("public/sitemap", 3600);
  return (data?.stores || []).flatMap(store => [
    { url: `${SITE_ORIGIN}/shop/${store.slug}`, changeFrequency: "daily" as const, priority: 1 },
    ...["about", "careers", "customer-care"].map(page => ({ url: `${SITE_ORIGIN}/shop/${store.slug}/${page}`, changeFrequency: "monthly" as const, priority: 0.5 })),
    ...store.items.map(item => ({ url: `${SITE_ORIGIN}/shop/${store.slug}/p/${encodeURIComponent(item.key)}`, lastModified: new Date(item.updated_at), changeFrequency: "weekly" as const, priority: 0.8 })),
  ]);
}
