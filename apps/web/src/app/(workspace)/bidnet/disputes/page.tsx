import type { Metadata } from "next";
import { BidnetDisputes } from "@/components/bidnet/disputes";

export const metadata: Metadata = { title: "Disputes & clarifications | BIDNET" };
export default async function Page({ searchParams }: { searchParams: Promise<{ id?: string }> }) {
  const p = await searchParams;
  return <BidnetDisputes key={p.id ?? "list"} caseId={p.id} />;
}
