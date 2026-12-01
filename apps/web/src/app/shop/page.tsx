import { redirect } from "next/navigation";
import { Storefront } from "@/components/commerce/storefront";
import { publicGet } from "@/lib/server-api";

/** With a single open storefront there is nothing to choose: go straight to it. */
export default async function ShopPage() {
  const stores = await publicGet<{ slug: string; title: string }[]>("public/stores", 60);
  if (stores?.length === 1) redirect(`/shop/${stores[0].slug}`);
  return <Storefront />;
}
