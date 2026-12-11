import type { Metadata } from "next";
import { ReclaimTeam } from "@/components/reclaim/account";
export const metadata: Metadata = { title: "Team | RECLAIM", robots: { index: false } };
export default function Page() { return <ReclaimTeam/>; }
