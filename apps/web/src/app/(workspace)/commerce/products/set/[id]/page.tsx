import { ProductEditor } from "@/components/commerce/product-editor";
export default async function EditSetPage({ params }: { params: Promise<{ id: string }> }) { const { id } = await params; return <ProductEditor setId={id}/>; }
