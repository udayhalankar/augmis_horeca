import type { MetadataRoute } from "next";
import { SITE_ORIGIN } from "@/lib/server-api";

/** Only the public storefront (and its images and documents) is for search engines; the business workspace is not. */
export default function robots(): MetadataRoute.Robots {
  return {
    rules: [{ userAgent: "*", allow: ["/shop/", "/api/public/stores/", "/supplier-registration/", "/sitemap.xml"], disallow: ["/"] }],
    sitemap: `${SITE_ORIGIN}/sitemap.xml`,
  };
}
