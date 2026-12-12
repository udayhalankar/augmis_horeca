import { Suspense } from "react";
import type { Metadata } from "next";
import { ReclaimNewRequest } from "@/components/reclaim/requests";
export const metadata: Metadata = { title: "Ask for a service | RECLAIM", robots: { index: false } };
export default function Page() { return <Suspense><ReclaimNewRequest/></Suspense>; }
