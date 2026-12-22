import type { Metadata } from "next";
import { BidnetTeam } from "@/components/bidnet/team";

export const metadata: Metadata = { title: "Team & roles | BIDNET" };
export default function Page() { return <BidnetTeam />; }
