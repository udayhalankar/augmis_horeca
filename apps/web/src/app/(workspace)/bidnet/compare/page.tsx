import type { Metadata } from "next";
import { BidnetCompare } from "@/components/bidnet/compare";

export const metadata: Metadata = { title: "Compare 2 suppliers | BIDNET" };
export default async function Page({ searchParams }: { searchParams: Promise<{ a?: string; b?: string }> }) {
  const p = await searchParams;
  return <BidnetCompare first={p.a} second={p.b} />;
}
