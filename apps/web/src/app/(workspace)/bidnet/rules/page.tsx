import type { Metadata } from "next";
import { BidnetRules } from "@/components/bidnet/rules";

export const metadata: Metadata = { title: "Sourcing rules | BIDNET" };
export default function Page() { return <BidnetRules />; }
