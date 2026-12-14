import type { Metadata } from "next";
import { ReclaimProvider } from "@/components/reclaim/profile";
export const metadata: Metadata = { title: "Provider | RECLAIM", robots: { index: false } };
export default function Page() { return <ReclaimProvider/>; }
