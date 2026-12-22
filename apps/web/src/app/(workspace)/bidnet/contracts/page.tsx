import type { Metadata } from "next";
import { BidnetContracts } from "@/components/bidnet/contracts";

export const metadata: Metadata = { title: "PO / contract draft | BIDNET" };
export default function Page() { return <BidnetContracts />; }
