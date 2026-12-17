import type { Metadata } from "next";
import { ReclaimRequests } from "@/components/reclaim/requests";
export const metadata: Metadata = { title: "My requests | SevaSutra", robots: { index: false } };
export default function Page() { return <ReclaimRequests/>; }
