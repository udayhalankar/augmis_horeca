import { ProductEditor } from "@/components/commerce/product-editor";
export default async function EditProductPage({ params }: { params: Promise<{ id: string }> }) { const { id } = await params; return <ProductEditor productId={id}/>; }
