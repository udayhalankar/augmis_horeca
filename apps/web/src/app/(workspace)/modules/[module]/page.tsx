import { redirect } from "next/navigation";
import ModulePage from "@/components/module-page";
import {ProcurementRedirect} from '@/components/procurement/workspace';

export default async function BusinessModule({ params }: { params: Promise<{ module: string }> }) {
  const { module } = await params;
  if (module === 'srm') return <ProcurementRedirect/>;
  if (module === 'reports') redirect('/reports');
  if (module === 'owner') redirect('/control-tower');
  if (module === 'finance') redirect('/finance');
  if (module === 'approvals') redirect('/approvals');
  if (module === 'documents') redirect('/documents');
  if (module === 'work') redirect('/work');
  if (module === 'documents') redirect('/documents');
  if (module === 'work') redirect('/work');
  if (module === 'logistics') redirect('/logistics');
  if (module === 'wms') redirect('/wms');
  if (module === "sales") redirect("/sales");
  if (module === "crm") redirect("/crm");
  if (module === "masters") redirect("/masters");
  if (["users", "roles", "audit"].includes(module)) redirect(`/admin/${module}`);
  if (module === "commerce") redirect("/commerce");
  return <ModulePage params={params} />;
}



