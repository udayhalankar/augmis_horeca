import type { Metadata } from "next";
import { ReclaimAccount } from "@/components/reclaim/account";
export const metadata: Metadata = { title: "Account | SevaSutra", robots: { index: false } };
export default function Page() { return <ReclaimAccount/>; }
