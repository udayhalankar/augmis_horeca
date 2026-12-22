import type { Metadata } from "next";
import { BidnetContractApproval } from "@/components/bidnet/contract-approval";

export const metadata: Metadata = { title: "Contract approval | BIDNET" };
export default async function Page({ searchParams }: { searchParams: Promise<{ id?: string }> }) {
  const p = await searchParams;
  return <BidnetContractApproval key={p.id ?? "list"} contractId={p.id} />;
}
