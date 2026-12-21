import {hasUnselectedReference} from '@nexahoreca/shared';
import type { PendingOperation } from "@nexahoreca/shared";
import type { components } from "./schema";
export * from './wms';
export * from './customer-service';
export * from './procurement';
export * from './onboarding';
export * from './logistics';
export * from './wms';

export type UserInfo = components["schemas"]["UserInfo"];
export type TokenPair = components["schemas"]["TokenPair"];
export type Overview = components["schemas"]["PlatformOverview"];
export type ModuleInfo = components["schemas"]["ModuleInfo"];
export type SyncedNote = components["schemas"]["SyncedNote"];
export type SyncResult = components["schemas"]["SyncResult"];
export type RoleInfo = { code: string; name: string; permissions: string[] };
export type AuditInfo = { id: string; action: string; actor_id: string | null; request_id: string; created_at: string };
export type ProductInput = components["schemas"]["ProductInput-Input"];
export type CustomerInput = components["schemas"]["CustomerInput-Input"];
export type SupplierInput = components["schemas"]["SupplierInput"];
export type WarehouseInput = components["schemas"]["WarehouseInput"];
export type PricingInput = components["schemas"]["PricingInput"];
export type BasketInput = components["schemas"]["BasketInput"];
export type PriceResult = components["schemas"]["PriceResult"];
export type BasketResult = components["schemas"]["BasketResult"];
export type CommercialPolicy = components["schemas"]["PolicyInput-Output"];
export type PricingRecord = { id: string; values: Record<string, unknown>; labels: Record<string, string>; created_at: string; updated_at: string };
export type Schema = { type?: string; readOnly?: boolean; title?: string; label?: string; description?: string; default?: unknown; $ref?: string; anyOf?: Schema[]; enum?: string[]; properties?: Record<string, Schema>; required?: string[]; $defs?: Record<string, Schema>; items?: Schema; reference?: string; multiple?: boolean; bank?: boolean; minLength?: number; maxLength?: number; minimum?: number; maximum?: number; format?: string; location_picker?: boolean };
export type ResourceDefinition = { key: string; title: string; group: string; can_manage: boolean; schema: Schema };
export type MasterRecord = { id: string; values: Record<string, unknown>; created_at: string; updated_at: string; bank_account_masked?: string | null };
export type Page<T> = { items: T[]; total: number; page: number; page_size: number };
export type Lookup = { id: string; name: string; code: string; is_active?: boolean };
export type Attachment = { id: string; filename: string; content_type: string; size_bytes: number; created_at: string };
export type AdminRecord = Record<string, unknown> & { id: string; version: number };

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public requestId?: string, public fields?: { field: string; message: string }[]) {
    super(message);
    this.name = "ApiError";
  }
}

type Options = {
  baseUrl: string;
  getAccessToken?: () => string | null;
  refreshSession?: () => Promise<boolean>;
  fetcher?: typeof fetch;
};

export function createApiClient(options: Options) {
  let refreshing: Promise<boolean> | null = null;
  const transport = options.fetcher ?? fetch;

  async function request<T>(path: string, method = "GET", body?: unknown, retry = true, binary = false): Promise<T> {
    if (body !== undefined && hasUnselectedReference(body)) throw new ApiError(422, 'reference_selection_required', 'Select an existing record from the search results for each unfinished lookup field.');
    const headers: Record<string, string> = {};
    const multipart = typeof FormData !== "undefined" && body instanceof FormData;
    if (body !== undefined && !multipart) headers["Content-Type"] = "application/json";
    const token = options.getAccessToken?.();
    if (token) headers.Authorization = `Bearer ${token}`;
    let response: Response;
    try {
      response = await transport(`${options.baseUrl.replace(/\/$/, "")}${path}`, {
        method, headers, body: body === undefined ? undefined : multipart ? body as FormData : JSON.stringify(body),
        cache: "no-store", signal: AbortSignal.timeout(path === "/market-data/post-offices/import" || path === "/market-data/outlets/fill-pincodes" || path === "/market-data/outlets/check-emails" || path === "/market-data/contact-blocks/check-list" || path === "/commerce/admin/catalog/import" ? 600000 : path === "/crm/prospects/import" || path === "/market-data/outlets/batch" || path.startsWith("/market-data/territories") ? 75000 : 15000),
      });
    } catch {
      throw new ApiError(0, "network_unavailable", "Cannot connect. Check your connection and try again.");
    }
    if (response.status === 401 && retry && options.refreshSession && !path.startsWith("/auth/login")) {
      refreshing ??= options.refreshSession().finally(() => { refreshing = null; });
      if (await refreshing) return request<T>(path, method, body, false, binary);
    }
    if (!response.ok) {
      const data = await response.json().catch(() => null);
      throw new ApiError(response.status, data?.error?.code ?? "request_failed",
        data?.error?.message ?? "The request could not be completed.", data?.error?.request_id, data?.error?.fields);
    }
    if (response.status === 204) return undefined as T;
    if (binary) return await response.blob() as T;
    return response.json() as Promise<T>;
  }

  return {
    request,
    store: (slug: string) => request<StoreInfo>(`/public/stores/${encodeURIComponent(slug)}`, "GET", undefined, false),
    storeProducts: (slug: string, query = "") => request<Page<StoreProduct>>(`/public/stores/${encodeURIComponent(slug)}/products?${query}`, "GET", undefined, false),
    storeItem: (slug: string, key: string) => request<StoreItem>(`/public/stores/${encodeURIComponent(slug)}/items/${encodeURIComponent(key)}`, "GET", undefined, false),
    storeReviews: (slug: string, itemId: string, query = "") => request<StoreReviews>(`/public/stores/${encodeURIComponent(slug)}/items/${itemId}/reviews${query ? `?${query}` : ""}`, "GET", undefined, false),
    myReview: (itemId: string) => request<{ review: StoreReview | null; verified_purchase: boolean }>(`/portal/reviews/${itemId}`),
    saveReview: (itemId: string, body: { rating: number; title: string; body: string; command_id: string }) => request<StoreReview>(`/portal/reviews/${itemId}`, "PUT", body),
    deleteReview: (itemId: string) => request<{ deleted: boolean }>(`/portal/reviews/${itemId}`, "DELETE"),
    wishlist: () => request<{ ids: string[]; items: StoreProduct[] }>("/portal/wishlist"),
    wishlistAdd: (itemId: string) => request<{ saved: boolean }>(`/portal/wishlist/${itemId}`, "PUT", {}),
    wishlistRemove: (itemId: string) => request<{ saved: boolean }>(`/portal/wishlist/${itemId}`, "DELETE"),
    storeCategories: (slug: string) => request<StoreCategory[]>(`/public/stores/${encodeURIComponent(slug)}/categories`, "GET", undefined, false),
    portalMe: () => request<PortalIdentity>("/portal/me"),
    portalCart: () => request<PortalCart>("/portal/cart"),
    portalSaveCart: (body: Record<string, unknown>) => request<PortalCart>("/portal/cart", "PUT", body),
    portalQuote: () => request<PortalQuote>("/portal/cart/quote", "POST", {}),
    portalPrice: (body: CartLine) => request<PortalPrice>("/portal/price", "POST", body),
    portalCheckout: (body: Record<string, unknown>) => request<PortalOrder>("/portal/checkout", "POST", body),
    portalOrders: (page = 1, q = "") => request<Page<PortalOrder>>(`/portal/orders?page=${page}${q ? `&q=${encodeURIComponent(q)}` : ""}`),
    portalOrder: (id: string) => request<PortalOrder>(`/portal/orders/${id}`),
    portalReorder: (id: string, body: Record<string, unknown>) => request<PortalCart>(`/portal/orders/${id}/reorder`, "POST", body),
    portalAccount: () => request<PortalAccount>("/portal/account"),
    portalEnquiries: (page = 1) => request<PackagingEnquiry[]>(`/portal/enquiries?page=${page}`),
    portalEnquiry: (body: Record<string, unknown>) => request<PackagingEnquiry>("/portal/enquiries", "POST", body),
    portalSubmitEnquiry: (id: string, body: Record<string, unknown>) => request<PackagingEnquiry>(`/portal/enquiries/${id}/submit`, "POST", body),
    portalUpload: (id: string, body: FormData) => request<PackagingEnquiry>(`/portal/enquiries/${id}/files`, "POST", body),
    salesCatalog: () => request<ResourceDefinition[]>("/sales/catalog"),
    salesOverview: () => request<SalesOverview>("/sales/overview"),
    salesLookup: (resource: string, query = "") => { const [kind, context] = resource.split("?"); if (kind === "addresses" && !new URLSearchParams(context).get("customer_id")) return Promise.resolve<Lookup[]>([]); return request<Lookup[]>(`/sales/lookups/${encodeURIComponent(kind)}?${context ? `${context}&` : ""}${query}`); },
    salesList: (resource: "quotations" | "orders", query = "") => request<Page<SalesSummary>>(`/sales/${resource}?${query}`),
    salesGet: (resource: "quotations" | "orders", id: string) => request<SalesDocument>(`/sales/${resource}/${id}`),
    salesSave: (resource: "quotations" | "orders", values: Record<string, unknown>, id?: string) => request<SalesDocument>(`/sales/${resource}${id ? `/${id}` : ""}`, id ? "PUT" : "POST", values),
    salesAction: (resource: "quotations" | "orders", id: string, action: string, values: Record<string, unknown>) => request<SalesDocument>(`/sales/${resource}/${id}/${encodeURIComponent(action)}`, "POST", values),
    salesRevisions: (id: string) => request<QuoteRevisionSummary[]>(`/sales/quotations/${id}/revisions`),
    salesRevision: (id: string, revision: number) => request<Quotation>(`/sales/quotations/${id}/revisions/${revision}`),
    salesApprovals: () => request<{ quotations: SalesSummary[]; orders: SalesSummary[] }>("/sales/approvals"),
    salesPositions: () => request<CreditPosition[]>("/sales/credit-positions"),
    salesSavePosition: (values: Record<string, unknown>) => request<CreditPosition>("/sales/credit-positions", "POST", values),
    salesRepeatProfiles: () => request<RepeatProfile[]>("/sales/repeat-profiles"),
    salesSaveRepeatProfile: (values: Record<string, unknown>, id?: string) => request<RepeatProfile>(`/sales/repeat-profiles${id ? `/${id}` : ""}`, id ? "PUT" : "POST", values),
    salesGenerateReminders: (commandId: string) => request<{ created: number; reassigned: number }>("/sales/repeat/generate", "POST", { command_id: commandId }),
    salesReminders: () => request<RepeatReminder[]>("/sales/repeat/reminders"),
    salesDismissReminder: (id: string, values: Record<string, unknown>) => request<RepeatReminder>(`/sales/repeat/reminders/${id}/dismiss`, "POST", values),
    pricingCatalog: () => request<ResourceDefinition[]>("/pricing/catalog"),
    pricingSchema: () => request<Schema>("/pricing/calculator-schema"),
    pricingList: (resource: string, query: string) => request<Page<PricingRecord>>(`/pricing/${encodeURIComponent(resource)}?${query}`),
    pricingGet: (resource: string, id: string) => request<PricingRecord>(`/pricing/${encodeURIComponent(resource)}/${encodeURIComponent(id)}`),
    pricingSave: (resource: string, values: Record<string, unknown>, id?: string) => request<PricingRecord>(`/pricing/${encodeURIComponent(resource)}${id ? `/${encodeURIComponent(id)}` : ""}`, id ? "PUT" : "POST", values),
    pricingPolicy: () => request<CommercialPolicy>("/pricing/policy"),
    savePricingPolicy: (values: Record<string, unknown>) => request<CommercialPolicy>("/pricing/policy", "PUT", values),
    calculatePrice: (values: PricingInput, scope?: "crm" | "sales" | "commerce") => request<PriceResult>(scope ? `/${scope}/pricing` : "/pricing/calculate", "POST", values),
    calculateBasket: (values: BasketInput, scope?: "crm" | "sales" | "commerce") => request<BasketResult>(scope ? `/${scope}/pricing/basket` : "/pricing/basket", "POST", values),
    crmCatalog: () => request<ResourceDefinition[]>("/crm/catalog"),
    crmList: (resource: string, query = "") => request<Page<CRMRecord>>(`/crm/${encodeURIComponent(resource)}?${query}`),
    crmGet: (resource: string, id: string) => request<CRMRecord>(`/crm/${encodeURIComponent(resource)}/${encodeURIComponent(id)}`),
    crmSave: (resource: string, values: Record<string, unknown>, id?: string) => request<CRMRecord>(`/crm/${encodeURIComponent(resource)}${id ? `/${encodeURIComponent(id)}` : ""}`, id ? "PUT" : "POST", values),
    crmLookup: (resource: string, query = "") => request<Lookup[]>(`/crm/lookups/${encodeURIComponent(resource)}?${query}`),
    crmFieldState: () => request<CRMFieldState>("/crm/field-state"),
    crmDashboard: (query = "") => request<CRMDashboard>(`/crm/dashboard?${query}`),
    crmDay: (action: "start" | "end", values: components["schemas"]["DayCommand"]) => request<CRMRecord>(`/crm/attendance/${action}`, "POST", values),
    crmStartVisit: (values: CRMVisitStart) => request<CRMRecord>("/crm/visits/start", "POST", values),
    crmFinishVisit: (id: string, values: CRMVisitFinish) => request<CRMRecord>(`/crm/visits/${id}/finish`, "POST", values),
    crmVisitNote: (id: string, values: CRMVisitNote) => request<CRMRecord>(`/crm/visits/${id}/notes`, "POST", values),
    crmDecision: (id: string, values: components["schemas"]["ExpenseDecision"]) => request<CRMRecord>(`/crm/expenses/${id}/decision`, "POST", values),
    crmConvert: (id: string, values: components["schemas"]["ConvertProspect"]) => request<CRMRecord>(`/crm/prospects/${id}/convert`, "POST", values),
    crmImportPreview: (file: Blob, name: string) => { const body = new FormData(); body.append("file", file, name); return request<CRMImportPreview>("/crm/prospects/import-preview", "POST", body); },
    crmImport: (values: Record<string, unknown>) => request<{ created: number; skipped_duplicates: number }>("/crm/prospects/import", "POST", values),
    crmDownloadReceipt: (id: string, fileId: string) => request<Blob>(`/crm/expenses/${id}/files/${fileId}`, "GET", undefined, true, true),
    crmFiles: (id: string) => request<Attachment[]>(`/crm/expenses/${id}/files`),
    crmUploadReceipt: (id: string, body: FormData) => request<Attachment>(`/crm/expenses/${id}/files`, "POST", body),
    masterCatalog: () => request<ResourceDefinition[]>("/masters/catalog"),
    masterList: (resource: string, query: string) => request<Page<MasterRecord>>(`/masters/${encodeURIComponent(resource)}?${query}`),
    masterGet: (resource: string, id: string) => request<MasterRecord>(`/masters/${encodeURIComponent(resource)}/${encodeURIComponent(id)}`),
    masterSave: (resource: string, values: Record<string, unknown>, id?: string) => request<MasterRecord>(`/masters/${encodeURIComponent(resource)}${id ? `/${encodeURIComponent(id)}` : ""}`, id ? "PUT" : "POST", values),
    lookup: (resource: string, query: string) => request<Lookup[]>(`/masters/lookups/${encodeURIComponent(resource)}?${query}`),
    productFiles: (id: string) => request<Attachment[]>(`/masters/products/${id}/files`),
    uploadProductFile: (id: string, file: Blob, name: string) => { const body = new FormData(); body.append("file", file, name); return request<Attachment>(`/masters/products/${id}/files`, "POST", body); },
    login: (email: string, password: string, clientName: string) => request<TokenPair>("/auth/login", "POST", { email, password, client_name: clientName }, false),
    me: () => request<UserInfo>("/auth/me"),
    overview: () => request<Overview>("/platform/overview"),
    module: (id: string) => request<ModuleInfo>(`/platform/modules/${encodeURIComponent(id)}`),
    users: () => request<UserInfo[]>("/platform/users"),
    roles: () => request<RoleInfo[]>("/platform/roles"),
    audit: () => request<AuditInfo[]>("/platform/audit"),
    synchronize: (operation: PendingOperation) => request<SyncResult>("/sync/operations", "POST", operation),
    notes: () => request<SyncedNote[]>("/sync/notes"),
  };
}

export type CRMRecord = { id: string; values: Record<string, unknown>; facts: Record<string, unknown>; labels: Record<string, string>; created_at: string; updated_at: string };
export type CRMPosition = components["schemas"]["Position"];
export type CRMVisitStart = components["schemas"]["VisitStart"];
export type CRMVisitFinish = components["schemas"]["VisitFinish"];
export type CRMVisitNote = components["schemas"]["VisitNote"];
export type CRMFieldState = { today: string; attendance: CRMRecord | null; visit: CRMRecord | null };
export type CRMDashboard = { starts_on: string; ends_on: string; currency: string; prospects_added: number; new_accounts: number; cohort_conversion_percent: number | null; completed_visits: number; open_visits: number; open_opportunities: number; pipeline_value: string; pipeline_as_of: string; sales: null; collections: null; financial_actuals_status: string; sample_cost: string; sample_conversion_percent: number | null; submitted_expenses: number; approved_expense_amount: string; performance: { executive_id: string; name: string; prospects_added: number; new_accounts: number; visits: number; pipeline_value: string; weighted_pipeline: string; sales: null; collections: null }[] };
export type CRMImportPreview = { total: number; rows: { row: number; values: Record<string, unknown> | null; duplicate: boolean; error: string | null }[] };




export type QuotationInput = components["schemas"]["QuotationInput"];
export type SalesOrderInput = components["schemas"]["OrderInput"];
export type Quotation = components["schemas"]["QuotationOutput"];
export type SalesOrder = components["schemas"]["OrderOutput"];
export type SalesDocument = Quotation | SalesOrder;
export type SalesSnapshot = components["schemas"]["DocumentSnapshot"];
export type SalesCredit = components["schemas"]["CreditResult"];
export type SalesSummary = { id: string; code: string; customer_name: string; status: string; version: number; total_amount: string; currency: string; updated_at: string; revision?: number; valid_until?: string; source?: string; commercial_status?: string; credit_status?: string };
export type QuoteRevisionSummary = { id: string; revision_number: number; note: string; created_at: string; total_amount: string; valid_until: string };
export type CreditPosition = { id: string; version: number; customer_id: string; customer_name: string; as_of_date: string; currency: string; outstanding: string; overdue: string; source_reference: string; notes: string; covered_orders: { order_id: string; accounted_amount: string; source_reference: string }[] };
export type RepeatProfile = { id: string; version: number; customer_id: string; product_id: string; customer_name: string; product_name: string; cycle_days: number | null; reminder_days_before: number; is_active: boolean; estimated_cycle_days: number | null; cycle_source: string; last_order_id: string | null; last_order_code: string | null; last_order_date: string | null; expected_reorder_date: string | null; reminder_date: string | null };
export type RepeatReminder = { id: string; version: number; customer_name: string; product_name: string; status: string; work_plan_id: string; expected_reorder_date: string; reminder_date: string; note: string };
export type SalesOverview = { today: string; orders: number; quotations: number; confirmed_demand: number; credit_holds: number; commercial_pending: number };




export type StoreAccent = "teal" | "navy" | "green" | "burgundy" | "amber" | "violet" | "slate";
export type StoreConfig = {
  branding: { accent: StoreAccent; mark: string; tagline: string; footer_text: string };
  announcement: { enabled: boolean; text: string; tone: "info" | "success" | "warning"; link_label: string; link_url: string };
  home: { show_hero: boolean; hero_kicker: string; hero_note: string; cta_label: string; show_promos: boolean; show_categories: boolean; featured_category_ids: string[]; show_usps: boolean; usps: { title: string; text: string }[] };
  catalogue: { page_size: 12 | 24 | 36 | 48; sort: "name" | "code" | "newest"; show_sku: boolean; show_availability: boolean; guest_price_text: string };
  checkout: { delivery_methods: ("delivery" | "pickup")[]; require_reference: boolean; reference_label: string; allow_notes: boolean; min_lead_days: number; checkout_note: string };
  features: { packaging_enquiries: boolean; customer_auctions: boolean; reorder: boolean; support_link: boolean; supplier_auctions_link: boolean; reviews: boolean; wishlist: boolean };
  contact: { email: string; phone: string; whatsapp: string; address: string; hours: string };
  policies: { terms: string; returns: string; privacy: string };
  seo: { meta_title: string; meta_description: string };
  pages: StorePages;
  footer: StoreFooter;
};
export type PaymentMethod = "upi" | "visa" | "mastercard" | "rupay" | "amex" | "netbanking" | "neft_rtgs" | "cheque" | "cash" | "credit_account";
export type StoreFooter = { help_band: boolean; help_heading: string; payment_methods: PaymentMethod[]; app_ios_url: string; app_android_url: string; facebook: string; x: string; instagram: string; linkedin: string; youtube: string };
export type StoreRating = { average: number; count: number };
export type StoreReview = { id: string; author: string; rating: number; title: string; body: string; verified: boolean; created_at: string; updated_at: string; status?: "published" | "hidden" };
export type StoreReviews = { summary: { average: number | null; count: number; distribution: Record<string, number> }; items: StoreReview[]; total: number; page: number; page_size: number };
export type StoreOpening = { title: string; department: string; location: string; employment_type: "full_time" | "part_time" | "contract" | "internship"; experience: string; description: string; posted_on: string | null; is_open: boolean };
export type StorePages = { about_heading: string; about: string; show_careers: boolean; careers_intro: string; careers_email: string; openings: StoreOpening[]; care_intro: string; faqs: { question: string; answer: string }[] };
export type StoreInfo = { slug: string; title: string; introduction: string; is_enabled?: boolean; version?: number | null; fulfilment?: {out_of_stock:string;warehouse_ids:string[];disclose_quantity:boolean;fulfilment_policy:string}; config?: StoreConfig };
export type StoreCategory = { id: string; name: string; parent_id: string | null; product_count?: number; image_url?: string | null };
export type StoreAvailability = { status: string; label: string; available_quantity: string | null;policy?:string;can_order?:boolean;estimated_lead_days?:number|null };
export type StoreProduct = { rating?: StoreRating | null; id: string; code: string; name: string; brand?: string; description: string; category_id: string | null; subcategory_id: string | null; uom_id: string; uom_code: string; quantity_decimal_places: number; images: { id: string; url: string }[]; availability: StoreAvailability;
  kind?: "simple" | "configurable" | "grouped" | "bundle"; url_key?: string; is_new?: boolean; featured?: boolean; options?: Record<string, string>; variant_count?: number; options_summary?: string };
export type StoreVariant = { id: string; code: string; name: string; options: Record<string, string>; uom_id: string; uom_code: string; quantity_decimal_places: number; availability: StoreAvailability; images: { id: string; url: string }[]; url_key: string };
export type StoreItem = StoreProduct & { short_description: string; specs: { label: string; value: string }[]; breadcrumb: { id: string; name: string }[]; meta_title: string; meta_description: string; related: StoreProduct[];
  attributes?: { name: string; values: string[] }[]; variants?: StoreVariant[]; selected_id?: string;
  items?: StoreMember[]; options?: { title: string; input: "radio" | "select" | "checkbox" | "multi"; required: boolean; items: StoreMember[] }[];
  documents?: { id: string; title: string; kind: string; filename: string; size_bytes: number; content_type: string; url: string }[] };
export type StoreMember = StoreProduct & { default_qty: string; qty_editable: boolean; is_default: boolean };
export type PortalIdentity = { customer: { id: string; code: string; name: string; legal_name: string; gstin: string; status: string; is_active: boolean; billing_address: Record<string, string | null> }; store: StoreInfo; addresses: { id: string; label: string; address: Record<string,string | null> }[]; payment_terms: { id: string; name: string; days: number } | null };
export type CartLine = { product_id: string; quantity: string; uom_id?: string | null; bundle?: { id: string; ref: string; name: string } | null };
export type PortalCart = { id: string | null; version: number | null; lines: CartLine[] };
export type PortalPriceLine = { product_id: string; product_code: string; product_name: string; uom_id: string; uom_code: string; quantity: string; base_unit_price: string; final_unit_price: string; gross_amount: string; discount_amount: string; discount_percent: string; net_amount: string; tax_rate: string; tax_amount: string; line_total: string };
export type PortalPrice = { currency: string; gross_amount: string; discount_amount: string; net_amount: string; tax_amount: string; total_before_delivery: string; minimum_order: string; minimum_order_met: boolean; free_delivery_eligible: boolean | null; requires_review: boolean; lines: PortalPriceLine[] };
export type PortalQuote = { cart: PortalCart; pricing: PortalPrice; quote_token: string; delivery_charge: string; delivery_note: string;fulfilment?:import('./extended').FulfilmentPlan };
export type PortalOrder = { fulfilment?:import('./extended').FulfilmentPlan;version?:number;id: string; code: string; status: string; commercial_status: string; credit_status: string; customer_reference: string; created_at: string; confirmed_at: string | null; delivery: { method: string; address: Record<string,string | null>; requested_date: string | null; charge: string; tax_amount: string }; payment_terms: { name: string; days: number }; pricing: PortalPrice; total_amount: string; currency: string; timeline: { stage: string; at: string }[]; invoices: {id:string;code:string;kind:string;posted_on:string;due_on:string|null;amount:string;outstanding:string;currency:string}[]; invoices_available: boolean; delivery_status: string };
export type PortalAccount = { credit_limit: string; currency: string; outstanding: string | null; overdue: string | null; verified_as_of: string | null; balance_current: boolean; invoices: {id:string;code:string;kind:string;posted_on:string;due_on:string|null;amount:string;outstanding:string;currency:string}[]; invoices_available: boolean; outstanding_invoice_count: number | null; statement_scope: string };
export type PackagingEnquiry = { id: string; version: number; customer_id: string; customer_name: string; product_id: string | null; title: string; branding_requirements: string; quantity: string; unit: string; needed_by: string | null; status: string; response: string; quotation_id: string | null; offer: { code: string; revision: number; valid_until: string; pricing: PortalPrice; total_amount: string; currency: string } | null; files: { id: string; filename: string; content_type: string; size_bytes: number }[] };



export * from './reference-lookups';

export * from './finance';

export * from './approvals';

export * from './work';

export * from './documents';

export * from './control-tower';

export * from './reporting';

export * from './security';

export * from './business-events';
export * from './auctions';

export * from './operations';

export * from './extended';
