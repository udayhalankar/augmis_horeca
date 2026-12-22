import type { Metadata } from "next";
import { BidnetApprovalChains } from "@/components/bidnet/approval-chains";

export const metadata: Metadata = { title: "Approval chain builder | BIDNET" };
export default function Page() { return <BidnetApprovalChains />; }
