import type { Metadata } from "next";
import { MarketData } from "@/components/crm/market-data";

export const metadata: Metadata = { title: "Market data | NexaHORECA" };
export default function MarketDataPage() { return <MarketData />; }
