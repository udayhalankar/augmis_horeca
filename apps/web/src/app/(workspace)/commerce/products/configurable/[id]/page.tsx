import { ProductEditor } from "@/components/commerce/product-editor";
export default async function EditConfigurablePage({ params }: { params: Promise<{ id: string }> }) { const { id } = await params; return <ProductEditor familyId={id}/>; }
