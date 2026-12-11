import type { Metadata } from "next";
import { ReclaimOffer } from "@/components/reclaim/account";
export const metadata: Metadata = { title: "Offer services | RECLAIM", robots: { index: false } };
export default function Page() { return <ReclaimOffer/>; }
