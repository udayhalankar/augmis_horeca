import type { Metadata } from "next";
import { ReclaimRequest } from "@/components/reclaim/requests";
export const metadata: Metadata = { title: "Request | RECLAIM", robots: { index: false } };
export default function Page() { return <ReclaimRequest/>; }
