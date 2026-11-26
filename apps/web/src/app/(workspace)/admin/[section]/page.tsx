import {OrganisationWorkspace} from '@/components/masters/organisation-workspace';
import {SecurityWorkspace} from '@/components/masters/security-workspace';
import { AdminWorkspace } from "@/components/masters/admin-workspace";
export default async function AdminSectionPage({ params }: { params: Promise<{ section: string }> }) {
  const { section } = await params;
  if(section==="organisation") return <OrganisationWorkspace/>;
  if(section==="security") return <SecurityWorkspace/>;
  return <AdminWorkspace key={section} section={section} />;
}
