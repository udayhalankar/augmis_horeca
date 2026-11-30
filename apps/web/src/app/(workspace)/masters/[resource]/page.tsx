import { MasterWorkspace } from "@/components/masters/master-workspace";
import { StoreProducts } from "@/components/commerce/store-products";
export default async function ResourcePage({ params }: { params: Promise<{ resource: string }> }) {
  const { resource } = await params;
  // Products use the shared catalogue list and full-page editor, the same as Storefront › Products.
  if (resource === "products") return <StoreProducts standalone context="masters" />;
  return <MasterWorkspace key={resource} resourceKey={resource} />;
}
