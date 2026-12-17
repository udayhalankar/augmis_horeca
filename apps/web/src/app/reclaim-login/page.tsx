import type { Metadata } from "next";
import { ReclaimLogin } from "@/components/reclaim/portal";
export const metadata: Metadata = { title: "Sign in | SevaSutra", robots: { index: false } };
export default function Page() { return <ReclaimLogin/>; }
