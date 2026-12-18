import type { Metadata } from "next";
import { ReclaimPlaces } from "@/components/reclaim/served-places";
export const metadata: Metadata = { title: "Places with providers | SevaSutra", robots: { index: false } };
export default function Page() { return <ReclaimPlaces/>; }
