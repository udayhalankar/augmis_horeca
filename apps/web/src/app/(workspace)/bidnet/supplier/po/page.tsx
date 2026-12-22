import type { Metadata } from "next";
import { BidnetSupplierPo } from "@/components/bidnet/supplier";

export const metadata: Metadata = { title: "Supplier acceptance | BIDNET" };
export default async function Page({ searchParams }: { searchParams: Promise<{ id?: string }> }) {
  const p = await searchParams;
  return <BidnetSupplierPo key={p.id ?? "none"} contractId={p.id} />;
}
