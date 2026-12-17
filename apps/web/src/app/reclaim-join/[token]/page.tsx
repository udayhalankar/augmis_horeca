import type { Metadata } from "next";
import { ReclaimJoin } from "@/components/reclaim/account";
export const metadata: Metadata = { title: "Join a team | SevaSutra", robots: { index: false } };
export default function Page() { return <ReclaimJoin/>; }
