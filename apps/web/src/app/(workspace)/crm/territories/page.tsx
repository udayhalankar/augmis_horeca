import type { Metadata } from "next";
import { TerritoryPlanner } from "@/components/crm/territory-planner";

export const metadata: Metadata = { title: "Territory planner | NexaHORECA" };
export default function TerritoriesPage() { return <TerritoryPlanner />; }
