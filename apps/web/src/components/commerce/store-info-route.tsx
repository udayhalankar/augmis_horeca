/* Server side of the storefront information pages: metadata, structured data and the initial store record. */
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import type { StoreInfo } from "@nexahoreca/api-client";
import { Storefront } from "@/components/commerce/storefront";
import { INFO_PAGES, type InfoPage } from "@/components/commerce/store-info";
import { SITE_ORIGIN, jsonLd, publicGet } from "@/lib/server-api";

export type InfoProps = { params: Promise<{ slug: string }> };
const storePath = (slug: string) => `public/stores/${encodeURIComponent(slug)}`;

const DESCRIPTIONS: Record<InfoPage, (store: string) => string> = {
  about: s => `About ${s}: supplies for hotels, restaurants and cafés with agreed business prices and account ordering.`,
  careers: s => `Careers at ${s}: current openings in sales, warehousing, logistics and customer service.`,
  "customer-care": s => `Customer care at ${s}: contact details, order help, returns and frequently asked questions.`,
  "track-order": s => `Track an order placed with ${s} by order number or purchase order reference.`,
  support: s => `Register and follow complaints and returns with ${s}.`,
};

export function infoMetadata(page: InfoPage) {
  return async function generateMetadata({ params }: InfoProps): Promise<Metadata> {
    const { slug } = await params;
    const store = await publicGet<StoreInfo>(storePath(slug));
    if (store === null) return { title: "Storefront not found", robots: { index: false } };
    const name = store?.title || "Business storefront";
    const title = `${INFO_PAGES[page]} | ${name}`;
    const description = DESCRIPTIONS[page](name);
    const url = `${SITE_ORIGIN}/shop/${slug}/${page}`;
    return { title, description, alternates: { canonical: url }, openGraph: { type: "website", url, title, description, siteName: name },
      ...(page === "track-order" || page === "support" || (page === "careers" && store?.config?.pages?.show_careers === false) ? { robots: { index: false } } : {}) };
  };
}

export function infoPage(page: InfoPage) {
  return async function InfoRoute({ params }: InfoProps) {
    const { slug } = await params;
    const store = await publicGet<StoreInfo>(storePath(slug));
    if (store === null) notFound();
    if (store && page === "careers" && store.config?.pages?.show_careers === false) notFound();
    const url = `${SITE_ORIGIN}/shop/${slug}`;
    const crumbs = { "@context": "https://schema.org", "@type": "BreadcrumbList", itemListElement: [
      { "@type": "ListItem", position: 1, name: store?.title || "Store", item: url },
      { "@type": "ListItem", position: 2, name: INFO_PAGES[page], item: `${url}/${page}` }] };
    const openings = page === "careers" && store ? (store.config?.pages?.openings || []).filter(o => o.is_open).map(o => ({
      "@context": "https://schema.org", "@type": "JobPosting", title: o.title, description: o.description || o.title, datePosted: o.posted_on || undefined,
      employmentType: o.employment_type.toUpperCase(), hiringOrganization: { "@type": "Organization", name: store.title, sameAs: url },
      ...(o.location ? { jobLocation: { "@type": "Place", address: o.location } } : {}) })) : [];
    return <>
      {store && <script type="application/ld+json" dangerouslySetInnerHTML={jsonLd([crumbs, ...openings])} />}
      <Storefront slug={slug} infoPage={page} initial={store ? { store } : undefined} />
    </>;
  };
}
