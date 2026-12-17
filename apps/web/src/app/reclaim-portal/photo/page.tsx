import type { Metadata } from "next";
import { ReclaimPhoto } from "@/components/reclaim/account";
export const metadata: Metadata = { title: "Live photo | SevaSutra", robots: { index: false } };
export default function Page() { return <ReclaimPhoto/>; }
