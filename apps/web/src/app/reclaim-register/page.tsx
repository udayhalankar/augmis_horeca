import type { Metadata } from "next";
import { ReclaimRegister } from "@/components/reclaim/account";
export const metadata: Metadata = { title: "Register | RECLAIM", robots: { index: false } };
export default function Page() { return <ReclaimRegister/>; }
