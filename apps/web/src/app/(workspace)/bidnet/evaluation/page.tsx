import type { Metadata } from "next";
import { BidnetEvaluation } from "@/components/bidnet/evaluation";

export const metadata: Metadata = { title: "Supplier comparison | BIDNET" };
export default function Page() { return <BidnetEvaluation />; }
