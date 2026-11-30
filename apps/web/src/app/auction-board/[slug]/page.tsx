import { AuctionBoard } from "@/components/commerce/auction-board";
export default async function AuctionBoardPage({ params }: { params: Promise<{ slug: string }> }) { const { slug } = await params; return <AuctionBoard slug={slug} />; }
