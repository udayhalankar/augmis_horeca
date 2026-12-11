import type { Metadata } from "next";
import { ReclaimJoin } from "@/components/reclaim/account";
export const metadata: Metadata = { title: "Join a team | RECLAIM", robots: { index: false } };
export default function Page() { return <ReclaimJoin/>; }
