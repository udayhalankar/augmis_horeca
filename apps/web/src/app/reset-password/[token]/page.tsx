import type { Metadata } from "next";
import { ResetComplete } from "@/components/auth/reset-password";
export const metadata: Metadata = { title: "Set a new password", robots: { index: false }, referrer: "no-referrer" };
export default async function Page({ params, searchParams }: { params: Promise<{ token: string }>; searchParams: Promise<{ for?: string }> }) {
  return <ResetComplete token={(await params).token} brand={(await searchParams).for === "reclaim" ? "reclaim" : "horeca"} />;
}
