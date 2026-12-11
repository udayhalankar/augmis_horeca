import type { Metadata } from "next";
import { ResetRequest } from "@/components/auth/reset-password";
export const metadata: Metadata = { title: "Reset password", robots: { index: false } };
export default async function Page({ searchParams }: { searchParams: Promise<{ for?: string }> }) {
  return <ResetRequest brand={(await searchParams).for === "reclaim" ? "reclaim" : "horeca"} />;
}
