import type { Metadata } from "next";
import { BidnetHome } from "@/components/bidnet/home";

export const metadata: Metadata = { title: "Home | BIDNET" };
export default function Page() { return <BidnetHome />; }
