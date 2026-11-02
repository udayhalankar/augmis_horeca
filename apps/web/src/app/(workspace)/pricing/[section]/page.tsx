import { PricingWorkspace } from "@/components/pricing/pricing-workspace";
export default async function PricingSection({ params }: { params: Promise<{ section: string }> }) {
  const { section } = await params;
  return <PricingWorkspace key={section} section={section} />;
}
