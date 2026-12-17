import type { Metadata } from "next";
import { ReclaimOffer } from "@/components/reclaim/account";
export const metadata: Metadata = { title: "Offer services | SevaSutra", robots: { index: false } };
export default function Page() { return <ReclaimOffer/>; }
