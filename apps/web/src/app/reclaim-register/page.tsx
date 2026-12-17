import type { Metadata } from "next";
import { ReclaimRegister } from "@/components/reclaim/account";
export const metadata: Metadata = { title: "Register | SevaSutra", robots: { index: false } };
export default function Page() { return <ReclaimRegister/>; }
