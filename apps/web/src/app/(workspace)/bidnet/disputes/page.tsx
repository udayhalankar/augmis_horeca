import type { Metadata } from "next";
import { BidnetDisputes } from "@/components/bidnet/disputes";

export const metadata: Metadata = { title: "Disputes & clarifications | BIDNET" };
export default function Page() { return <BidnetDisputes />; }
