import type { Metadata } from "next";
import { BidnetSupplierHome } from "@/components/bidnet/supplier";

export const metadata: Metadata = { title: "Supplier dashboard | BIDNET" };
export default function Page() { return <BidnetSupplierHome />; }
