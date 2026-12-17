import type { Metadata } from "next";
import { ReclaimPortal } from "@/components/reclaim/portal";
export const metadata: Metadata = { title: "SevaSutra", robots: { index: false } };
export default function Page() { return <ReclaimPortal/>; }
