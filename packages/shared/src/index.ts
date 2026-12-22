export const MODULE_NAV = [
  { id: "operations", name: "Operations & progress", permission: "operations.view", icon: "O" },
  { id: "reports", name: "Reports & Analytics", permission: "reports.view", icon: "▥" },
  { id: "masters", name: "Master Data", permission: "masters.view", icon: "◫" },
  { id: "crm", name: "Sales CRM", permission: "crm.view", icon: "◎" },
  { id: "sales", name: "Sales Orders", permission: "sales.view", icon: "▤" },
  { id: "commerce", name: "Customer Commerce", permission: "commerce.view", icon: "▦" },
  { id: "wms", name: "Warehouse", permission: "wms.view", icon: "▣" },
  { id: "srm", name: "Procurement", permission: "srm.view", icon: "◇" },
  { id: "logistics", name: "Logistics", permission: "logistics.view", icon: "↗" },
  { id: "finance", name: "Finance", permission: "finance.view", icon: "₹" },
  { id: "service", name: "Customer Service", permission: "service.view", icon: "◉" },
  { id: "documents", name: "Documents", permission: "documents.view", icon: "▧" },
  { id: "work", name: "Tasks & Exceptions", permission: "work.view", icon: "☷" },
  { id: "approvals", name: "Approvals", permission: "approvals.view", icon: "✓" },
  { id: "owner", name: "Control Tower", permission: "owner.view", icon: "◈" },
] as const;

export function hasPermission(permissions: readonly string[], permission: string): boolean {
  return permissions.includes(permission);
}

export function visibleModules(permissions: readonly string[]) {
  return MODULE_NAV.filter((module) => hasPermission(permissions, module.permission));
}

export function validateNote(text: string): string {
  const value = text.trim();
  if (!value || value.length > 2000) throw new Error("Enter a note between 1 and 2,000 characters.");
  return value;
}

export type PendingOperation = {
  client_id: string;
  user_id: string;
  company_id: string;
  operation_type: "platform.note";
  client_created_at: string;
  payload: { text: string };
};

export function makeNoteOperation(id: string, text: string, actor: { user_id: string; company_id: string }, createdAt = new Date().toISOString()): PendingOperation {
  return { client_id: id, ...actor, operation_type: "platform.note", client_created_at: createdAt, payload: { text: validateNote(text) } };
}

export type QueueState = "pending" | "needs_review";
export function syncFailureAction(status: number): "retry" | "reauthenticate" | "needs_review" {
  if (status === 401) return "reauthenticate";
  if (status === 0 || status === 408 || status === 429 || status >= 500) return "retry";
  return "needs_review";
}

export type QueuedOperation = { operation: PendingOperation; state: QueueState; error: string };
export type QueueStore = {
  list: (scope: string) => Promise<QueuedOperation[]>;
  save: (scope: string, entry: QueuedOperation) => Promise<void>;
  remove: (scope: string, id: string) => Promise<void>;
  clear: (scope: string) => Promise<void>;
};

export async function flushQueue(scope: string, store: QueueStore, send: (operation: PendingOperation) => Promise<unknown>) {
  let sent = 0;
  for (const entry of await store.list(scope)) {
    if (entry.state === "needs_review") continue;
    try {
      await send(entry.operation);
      await store.remove(scope, entry.operation.client_id);
      sent += 1;
    } catch (error) {
      const status = typeof error === "object" && error !== null && "status" in error ? Number(error.status) : 0;
      const action = syncFailureAction(status);
      await store.save(scope, { ...entry, state: action === "needs_review" ? "needs_review" : "pending",
        error: error instanceof Error ? error.message : "Synchronization failed." });
      if (action !== "needs_review") break;
    }
  }
  return sent;
}

/** Only notes can queue: attendance/check-in always require a live fresh position. */
export type CRMNoteDraft = { visit_id: string; command_id: string; version: number; notes: string };
export type CRMNoteStore = {
  list(scope: string): Promise<CRMNoteDraft[]>;
  put(scope: string, draft: CRMNoteDraft): Promise<void>;
  remove(scope: string, commandId: string): Promise<void>;
};
export async function enqueueCRMNote(store: CRMNoteStore, scope: string, draft: CRMNoteDraft) {
  if (!scope || !draft.notes.trim() || draft.notes.length > 5000 || draft.version < 1) throw new Error("Enter visit notes up to 5,000 characters.");
  const entries = await store.list(scope);
  if (entries.some((entry) => entry.visit_id === draft.visit_id)) throw new Error("Synchronize or review the existing draft for this visit first.");
  if (entries.length >= 100) throw new Error("Synchronize existing drafts first.");
  await store.put(scope, draft);
}
export async function synchronizeCRMNotes<T>(store: CRMNoteStore, scope: string, send: (draft: CRMNoteDraft) => Promise<T>, onSaved?: (draft: CRMNoteDraft, result: T) => void) {
  for (const draft of await store.list(scope)) {
    const result = await send(draft);
    // Delete only the acknowledged command. An uncertain response leaves the same ID for retry.
    await store.remove(scope, draft.command_id);
    onSaved?.(draft, result);
  }
}

export type SalesLocalDraft = { command_id: string; values: Record<string, unknown>; company_id: string; user_id: string; created_at: string; state: "pending" | "needs_review"; error: string };
export type SalesDraftStore = { list(scope: string): Promise<SalesLocalDraft[]>; save(scope: string, draft: SalesLocalDraft): Promise<void>; remove(scope: string, id: string): Promise<void> };
export function createCommandIssuer(nextId: () => string) {
  let key = "", id = "";
  const normalize = (value: unknown): unknown => Array.isArray(value) ? value.map(normalize) : value && typeof value === "object" ? Object.fromEntries(Object.entries(value as Record<string, unknown>).sort(([a], [b]) => a.localeCompare(b)).map(([k,v]) => [k, normalize(v)])) : value;
  return { issue(action: string, values: unknown) { const nextKey = action + JSON.stringify(normalize(values)); if (nextKey !== key) { key = nextKey; id = nextId(); } return id; }, acknowledge() { key = ""; id = ""; } };
}
export async function enqueueSalesDraft(store: SalesDraftStore, draft: SalesLocalDraft) {
  if (hasUnselectedReference(draft)) throw new Error('Select existing records from the search results before saving this draft.');
  if (!draft.company_id || !draft.user_id || !draft.command_id) throw new Error("A signed-in account and command ID are required.");
  const scope = `${draft.company_id}:${draft.user_id}`; const rows = await store.list(scope);
  if (rows.some((row) => row.command_id === draft.command_id)) throw new Error("This draft is already queued. Synchronize or review it first.");
  if (rows.length >= 100) throw new Error("Synchronize existing order drafts first.");
  await store.save(scope, draft);
}
export async function synchronizeSalesDrafts<T>(store: SalesDraftStore, scope: string, send: (draft: SalesLocalDraft) => Promise<T>, saved?: (draft: SalesLocalDraft, result: T) => void) {
  for (const row of await store.list(scope)) {
    if (`${row.company_id}:${row.user_id}` !== scope) throw new Error("The order draft belongs to another signed-in account.");
    if (row.state === "needs_review") continue;
    try { const result = await send(row); await store.remove(scope, row.command_id); saved?.(row, result); }
    catch (error) {
      const status = Number((error as { status?: number }).status ?? 0);
      await store.save(scope, { ...row, state: syncFailureAction(status) === "needs_review" ? "needs_review" : "pending", error: error instanceof Error ? error.message : "Cannot synchronize this order draft." });
      if (syncFailureAction(status) !== "needs_review") throw error;
    }
  }
}

/** Add quantities exactly in the four decimal places accepted by commerce. */
export function addCartQuantity(left: string, right: string): string {
  const scaled = (text: string) => { if (!/^\d+(?:\.\d{1,4})?$/.test(text)) throw new Error("Enter a positive quantity with up to four decimal places."); const [whole, fraction = ""] = text.split("."); return Number(whole)*10000+Number(fraction.padEnd(4,"0")); };
  const total = scaled(left)+scaled(right); if (!Number.isSafeInteger(total) || total <= 0 || total > 9999999990000) throw new Error("Quantity must be greater than zero and no more than 999999999.");
  const fraction = String(total%10000).padStart(4,"0").replace(/0+$/,""); return String(Math.floor(total/10000))+(fraction ? `.${fraction}` : "");
}


export function formatPostalAddress(address: Record<string, unknown> | null | undefined): string {
  return ["line1","line2","city","state","postal_code","country"].map((key)=>address?.[key]).filter((value)=>typeof value === "string" && value.trim()).join(", ");
}


/** A lookup draft is never a valid record ID, even if the text resembles a UUID. */
export const UNSELECTED_REFERENCE = 'unselected-reference:';
export function hasUnselectedReference(value: unknown): boolean {
  if (typeof value === 'string') return value.startsWith(UNSELECTED_REFERENCE);
  if (Array.isArray(value)) return value.some(hasUnselectedReference);
  if (value && typeof value === 'object') return Object.values(value).some(hasUnselectedReference);
  return false;
}

export * from './audit';
export * from './auction-time';

/** Business ownership is shared; permission-filtered consumers supply the actual links. */
export const BUSINESS_NAVIGATION = [
 {label:'Enterprise / Control Tower',ids:['dashboard','owner','reports','operations']},
 {label:'Sales / O2C',ids:['crm','pricing','sales','commerce','store-products','product-approvals']},
 {label:'Supply Chain',ids:['onboarding','sourcing','srm','wms','logistics'],children:[
  {label:'SRM & Sourcing',ids:['onboarding','sourcing']},
  {label:'Purchasing / P2P',ids:['srm']},
  {label:'Warehouse & Logistics',ids:['wms','logistics']}
 ]},
 {label:'BIDNET',ids:['bidnet','auctions','auction-board','bidnet-evaluation','bidnet-contracts','bidnet-disputes','bidnet-approval-chains','bidnet-team','bidnet-supplier']},
 {label:'Finance',ids:['finance']},
 {label:'SevaSutra',ids:['reclaim-cases','reclaim-accounts','reclaim']},
 {label:'Master Data',ids:['masters']},
 {label:'Customer Service',ids:['service']},
 {label:'Approvals',ids:['approvals']},
 {label:'Tasks & Documents',ids:['work','documents']},
 {label:'Business Intelligence',ids:['market-data','places','territories','supplier-finder','ai-agents'],children:[
  {label:'Planning & Analytics',ids:['market-data','places','territories','supplier-finder']},
  {label:'AI agents',ids:['ai-agents']}
 ]},
 {label:'Administration',ids:['users','organisation','roles','admin','migration','events','audit','design-system']}
] as const;
