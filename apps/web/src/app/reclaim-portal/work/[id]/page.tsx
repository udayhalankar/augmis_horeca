import type { Metadata } from "next";
import { ReclaimWorkCase } from "@/components/reclaim/work";
export const metadata: Metadata = { title: "Request | RECLAIM", robots: { index: false } };
export default function Page() { return <ReclaimWorkCase/>; }
