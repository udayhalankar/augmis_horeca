import type { Metadata } from "next";
import { ReclaimPortal } from "@/components/reclaim/portal";
export const metadata: Metadata = { title: "RECLAIM", robots: { index: false } };
export default function Page() { return <ReclaimPortal/>; }
