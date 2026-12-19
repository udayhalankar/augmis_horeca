import type { Metadata } from "next";
import { BarcodeScan } from "@/components/barcode-scan";

export const metadata: Metadata = { title: "Scan a barcode | NexaHORECA" };
export default function ScanPage() { return <BarcodeScan />; }
