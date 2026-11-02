import { AdminWorkspace } from "@/components/masters/admin-workspace";
export default async function AdminSectionPage({ params }: { params: Promise<{ section: string }> }) {
  const { section } = await params;
  return <AdminWorkspace key={section} section={section} />;
}
