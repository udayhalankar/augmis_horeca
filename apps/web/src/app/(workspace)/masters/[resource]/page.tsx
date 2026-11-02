import { MasterWorkspace } from "@/components/masters/master-workspace";
export default async function ResourcePage({ params }: { params: Promise<{ resource: string }> }) {
  const { resource } = await params;
  return <MasterWorkspace key={resource} resourceKey={resource} />;
}
