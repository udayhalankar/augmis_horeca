import type { Metadata } from "next";
import { ReclaimProvider } from "@/components/reclaim/profile";
export const metadata: Metadata = { title: "Provider | SevaSutra", robots: { index: false } };
export default function Page() { return <ReclaimProvider/>; }
