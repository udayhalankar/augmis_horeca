import type { Metadata } from "next";
import { notFound } from "next/navigation";
import type { StoreInfo, StoreItem } from "@nexahoreca/api-client";
import { Storefront } from "@/components/commerce/storefront";
import type { PickerCategory } from "@/components/commerce/category-picker";
import { SITE_ORIGIN, absolute, jsonLd, publicGet } from "@/lib/server-api";

type Props = { params: Promise<{ slug: string; key: string }> };
const storePath = (slug: string) => `public/stores/${encodeURIComponent(slug)}`;
const load = (slug: string, key: string) => publicGet<StoreItem>(`${storePath(slug)}/items/${encodeURIComponent(decodeURIComponent(key))}`);

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug, key } = await params;
  const [item, store] = await Promise.all([load(slug, key), publicGet<StoreInfo>(storePath(slug))]);
  if (item === null || store === null) return { title: "Product not available", robots: { index: false } };
  if (!item || !store) return { title: "Product" };
  const title = `${item.meta_title || item.name} | ${store.title}`;
  const description = (item.meta_description || item.short_description || item.description || `${item.name} from ${store.title}.`).slice(0, 160);
  const url = `${SITE_ORIGIN}/shop/${slug}/p/${encodeURIComponent(item.url_key || key)}`;
  const images = item.images.slice(0, 4).map(im => ({ url: absolute(im.url), alt: item.name }));
  return { title, description, alternates: { canonical: url }, openGraph: { type: "website", url, title, description, siteName: store.title, images },
    twitter: { card: images.length ? "summary_large_image" : "summary", title, description, images: images.map(i => i.url) } };
}

export default async function ProductRoute({ params }: Props) {
  const { slug, key } = await params;
  const [store, item, categories] = await Promise.all([publicGet<StoreInfo>(storePath(slug)), load(slug, key), publicGet<PickerCategory[]>(`${storePath(slug)}/categories`)]);
  if (store === null) notFound();
  if (!store) return <Storefront slug={slug} productKey={decodeURIComponent(key)} />;
  const base = `${SITE_ORIGIN}/shop/${slug}`;
  const data = item ? [
    { "@context": "https://schema.org", "@type": item.kind === "configurable" ? "ProductGroup" : "Product", name: item.name, sku: item.code,
      description: item.short_description || item.description, url: `${base}/p/${encodeURIComponent(item.url_key || key)}`,
      image: item.images.map(im => absolute(im.url)), brand: { "@type": "Brand", name: store.title },
      ...(item.breadcrumb.length ? { category: item.breadcrumb.map(c => c.name).join(" > ") } : {}),
      ...(item.specs.length ? { additionalProperty: item.specs.map(s => ({ "@type": "PropertyValue", name: s.label, value: s.value })) } : {}),
      // Availability is public; prices are agreed per business customer, so the offer deliberately carries no price.
      offers: { "@type": "Offer", url: `${base}/p/${encodeURIComponent(item.url_key || key)}`, priceCurrency: "INR",
        availability: `https://schema.org/${item.availability.status === "in_stock" ? "InStock" : item.availability.status === "out_of_stock" && item.availability.can_order !== false ? "BackOrder" : item.availability.can_order === false ? "OutOfStock" : "LimitedAvailability"}`,
        eligibleCustomerType: "http://purl.org/goodrelations/v1#Business", seller: { "@type": "Organization", name: store.title } },
      ...(item.kind === "configurable" && item.variants ? { productGroupID: item.code, variesBy: item.attributes?.map(a => a.name), hasVariant: item.variants.map(v => ({ "@type": "Product", name: v.name, sku: v.code, ...(v.images[0] ? { image: absolute(v.images[0].url) } : {}) })) } : {}) },
    { "@context": "https://schema.org", "@type": "BreadcrumbList", itemListElement: [{ "@type": "ListItem", position: 1, name: store.title, item: base },
      ...item.breadcrumb.map((c, i) => ({ "@type": "ListItem", position: i + 2, name: c.name, item: `${base}?category=${c.id}` })),
      { "@type": "ListItem", position: item.breadcrumb.length + 2, name: item.name }] },
  ] : [];
  return <>
    {item && <script type="application/ld+json" dangerouslySetInnerHTML={jsonLd(data)} />}
    <Storefront slug={slug} productKey={decodeURIComponent(key)} initial={{ store: store ?? null, categories: categories ?? null, item: item ?? null }} />
  </>;
}
