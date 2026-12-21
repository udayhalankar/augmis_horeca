import type { Metadata } from "next";
import { PlacesList } from "@/components/crm/places-list";

export const metadata: Metadata = { title: "Places | NexaHORECA" };
export default function PlacesPage() { return <PlacesList />; }
