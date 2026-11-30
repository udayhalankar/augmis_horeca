import { Storefront } from "@/components/commerce/storefront";
export default async function ProductRoute({ params }: { params: Promise<{ slug: string; key: string }> }) { const { slug, key } = await params; return <Storefront slug={slug} productKey={decodeURIComponent(key)} />; }
