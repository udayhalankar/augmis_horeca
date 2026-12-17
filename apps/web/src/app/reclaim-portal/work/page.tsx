import type { Metadata } from "next";
import { ReclaimWork } from "@/components/reclaim/work";
export const metadata: Metadata = { title: "Work | SevaSutra", robots: { index: false } };
export default function Page() { return <ReclaimWork/>; }
