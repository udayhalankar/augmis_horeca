import type { Metadata } from "next";
import { BidnetCompare } from "@/components/bidnet/compare";

export const metadata: Metadata = { title: "Compare 2 suppliers | BIDNET" };
export default async function Page({ searchParams }: { searchParams: Promise<{ auction?: string; a?: string; b?: string }> }) {
  const p = await searchParams;
  return <BidnetCompare key={`${p.auction}-${p.a}-${p.b}`} auctionId={p.auction} first={p.a} second={p.b} />;
}
