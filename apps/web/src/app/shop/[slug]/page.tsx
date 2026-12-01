import type { Metadata } from "next";
import { notFound } from "next/navigation";
import type { Page, StoreInfo, StoreProduct } from "@nexahoreca/api-client";
import { Storefront } from "@/components/commerce/storefront";
import type { PickerCategory } from "@/components/commerce/category-picker";
import { SITE_ORIGIN, absolute, jsonLd, publicGet } from "@/lib/server-api";

type Props = { params: Promise<{ slug: string }> };
const storePath = (slug: string) => `public/stores/${encodeURIComponent(slug)}`;

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  const store = await publicGet<StoreInfo>(storePath(slug));
  if (store === null) return { title: "Storefront not found", robots: { index: false } };
  if (!store) return { title: "Business storefront" };
  const title = store.config?.seo.meta_title || `${store.title} | Business supplies`;
  const description = store.config?.seo.meta_description || store.introduction || `${store.title}: catalogue, agreed business prices and ordering for hotels, restaurants and cafés.`;
  const url = `${SITE_ORIGIN}/shop/${slug}`;
  return { title, description, alternates: { canonical: url }, openGraph: { type: "website", url, title, description, siteName: store.title }, twitter: { card: "summary", title, description } };
}

export default async function StorePage({ params }: Props) {
  const { slug } = await params;
  const [store, categories, products] = await Promise.all([
    publicGet<StoreInfo>(storePath(slug)), publicGet<PickerCategory[]>(`${storePath(slug)}/categories`), publicGet<Page<StoreProduct>>(`${storePath(slug)}/products`),
  ]);
  if (store === null) notFound();
  if (!store) return <Storefront slug={slug} />; // API unreachable: the browser loads the data
  const url = `${SITE_ORIGIN}/shop/${slug}`;
  const contact = store.config?.contact;
  const data = [
    { "@context": "https://schema.org", "@type": "Store", name: store.title, description: store.introduction, url,
      ...(contact?.email ? { email: contact.email } : {}), ...(contact?.phone ? { telephone: contact.phone } : {}), ...(contact?.address ? { address: contact.address } : {}), ...(contact?.hours ? { openingHours: contact.hours } : {}) },
    ...(products?.items.length ? [{ "@context": "https://schema.org", "@type": "ItemList", name: `${store.title} catalogue`, itemListElement: products.items.map((p, i) => ({
      "@type": "ListItem", position: i + 1, url: `${url}/p/${encodeURIComponent(p.url_key || p.code.toLowerCase())}`, name: p.name, ...(p.images[0] ? { image: absolute(p.images[0].url) } : {}) })) }] : []),
  ];
  return <>
    <script type="application/ld+json" dangerouslySetInnerHTML={jsonLd(data)} />
    <Storefront slug={slug} initial={{ store: store ?? null, categories: categories ?? null, products: products ?? null }} />
  </>;
}
