import type { Metadata } from "next";
import { BidnetContractPrint } from "@/components/bidnet/contract-print";

export const metadata: Metadata = { title: "Print contract | BIDNET" };
export default async function Page({ searchParams }: { searchParams: Promise<{ id?: string }> }) {
  const p = await searchParams;
  return <BidnetContractPrint key={p.id ?? "none"} contractId={p.id} />;
}
