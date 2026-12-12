import { Suspense } from "react";
import type { Metadata } from "next";
import { ReclaimEditRequest } from "@/components/reclaim/requests";
export const metadata: Metadata = { title: "Change request | RECLAIM", robots: { index: false } };
export default function Page() { return <Suspense><ReclaimEditRequest/></Suspense>; }
