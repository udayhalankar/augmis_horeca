import type { Metadata } from "next";
import { ReclaimPhoto } from "@/components/reclaim/account";
export const metadata: Metadata = { title: "Live photo | RECLAIM", robots: { index: false } };
export default function Page() { return <ReclaimPhoto/>; }
