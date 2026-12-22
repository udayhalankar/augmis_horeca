import type { Metadata } from "next";
import { BidnetContractApproval } from "@/components/bidnet/contract-approval";

export const metadata: Metadata = { title: "Contract approval | BIDNET" };
export default function Page() { return <BidnetContractApproval />; }
