import type { Metadata } from "next";
import { BidnetContracts } from "@/components/bidnet/contracts";

export const metadata: Metadata = { title: "POs & contracts | BIDNET" };
export default async function Page({ searchParams }: { searchParams: Promise<{ id?: string }> }) {
  const p = await searchParams;
  return <BidnetContracts key={p.id ?? "list"} contractId={p.id} />;
}
