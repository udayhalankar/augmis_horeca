import type { ResourceDefinition, Page } from './index';
export type WmsAction = ResourceDefinition & { scope: 'new' | 'orders' | 'operations' };
export type WmsOperation = { id: string; code: string; kind: string; status: string; version: number; created_by: string; reviewed_by: string | null; reference: string; note: string; data: Record<string, unknown>; created_at: string; updated_at: string };
export type WmsBin = { id: string; bin_id: string; bin_code: string; bucket: string; quantity: string; reserved: string; version: number };
export type WmsBalance = { product_id: string; product_code: string; product_name: string; warehouse_id: string; warehouse_name: string; uom_code: string; on_hand: string; reserved: string; available: string; hold_damage: string; receiving: string; picked: string; in_transit: string; bins: WmsBin[] };
export type WmsReservation = { id: string; order_line_id: string; product_id: string; bin_id: string; bin_code: string; quantity: string; status: string; picker_name: string | null; staging_bin_code: string | null; picked_at: string | null };
export type WmsOrderSummary = { id: string; code: string; status: string; version: number; customer_name: string };
export type WmsOrder = WmsOrderSummary & { delivery: Record<string, unknown>; lines: { id: string; product_id: string; product_code: string; product_name: string; uom_id: string; base_quantity: string; reserved_quantity: string; shortage_quantity: string }[]; reservations: WmsReservation[]; packing: WmsOperation | null };
export type WmsLedger = { id: string; entry_number: number; operation_id: string; document_reference: string; product_code: string; bin_code: string; bucket: string; quantity_in: string; quantity_out: string; reserved_delta: string; balance_after: string; reserved_after: string; actor_id: string; created_at: string };
export type WmsRequirement = { id: string; product_id: string; product_code: string; warehouse_id: string; warehouse_name: string; quantity: string; status: string; reason: string; version: number };
export type WmsPage<T> = Page<T>;
export function wmsActions(actions: WmsAction[], scope: 'orders' | 'operations', status: string, kind?: string): WmsAction[] {
  const keys = scope === 'orders' ? ({credit_approved:['reserve','release'],allocated:['pick','release'],picking:['pick','pack','release'],packed:['dispatch','release']} as Record<string,string[]>)[status] || []
    : kind === 'stock-transfer' && status === 'in_transit' ? ['receive-transfer'] : kind === 'cycle-count' && status === 'counting' ? ['submit-count'] : ['adjustment','cycle-count'].includes(kind || '') && status === 'pending_approval' ? ['review'] : [];
  return actions.filter(a => a.scope === scope && a.can_manage && keys.includes(a.key));
}
