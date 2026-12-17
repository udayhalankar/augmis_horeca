import type { Metadata } from "next";
import { ReclaimTeam } from "@/components/reclaim/account";
export const metadata: Metadata = { title: "Team | SevaSutra", robots: { index: false } };
export default function Page() { return <ReclaimTeam/>; }
