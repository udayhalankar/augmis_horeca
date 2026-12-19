import type { Metadata } from "next";
import { StaffHome } from "@/components/staff-home";

export const metadata: Metadata = { title: "Home | NexaHORECA" };
/** The Staff app's home page; also works in a browser. */
export default function StaffHomePage() { return <StaffHome />; }
