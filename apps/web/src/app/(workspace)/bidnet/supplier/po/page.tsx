import type { Metadata } from "next";
import { BidnetSupplierPo } from "@/components/bidnet/supplier";

export const metadata: Metadata = { title: "Supplier acceptance | BIDNET" };
export default function Page() { return <BidnetSupplierPo />; }
