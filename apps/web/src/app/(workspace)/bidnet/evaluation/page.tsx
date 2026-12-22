import type { Metadata } from "next";
import { BidnetEvaluation } from "@/components/bidnet/evaluation";

export const metadata: Metadata = { title: "Supplier comparison | BIDNET" };
export default async function Page({ searchParams }: { searchParams: Promise<{ auction?: string }> }) {
  const p = await searchParams;
  return <BidnetEvaluation key={p.auction ?? "pick"} auctionId={p.auction} />;
}
