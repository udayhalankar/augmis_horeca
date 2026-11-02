# Step 6 — Customer E-Commerce

**Step 7 update:** Catalogue availability now reads the shared inventory balances, excluding reserved, quarantined, picked and in-transit stock. Products without inventory records remain unverified. WMS explicitly reserves the same credit-approved Sales Orders created by checkout; there is no separate commerce stock ledger. See [Inventory & WMS](STEP-7-INVENTORY-WMS.md). The validation figures below describe the original Step 6 delivery; current totals are in the root README.

The browser storefront is `/shop/<storefront-code>` on port **4000**. Internal
staff open **Customer Commerce** at `/commerce` to configure it. The Expo app has
a public catalogue and customer storefront screen. All use the API on **9001**.

## Delivered workflows

| Requirement | Behavior |
| --- | --- |
| Public catalogue | Categories/subcategories from Product Master, category descendants, SKU/name/description search, pagination, product details and explicitly published images. Only active products marked Publish to e-commerce appear. Public responses contain no price, cost, margin or private product documents. |
| Business login | Existing JWT sessions, secure browser cookies/native secure storage, a Customer role and administrator-managed mapping to one canonical Customer Master record. There is no public self-registration or client-selected customer ID. |
| Agreed pricing | Product price enquiry and cart calculations call the Step 3 pricing engine with the authenticated customer's identity and e-commerce channel. Customer contracts, price lists, quantity slabs, promotions, discounts and GST are shared with internal sales. |
| Cart | Persistent server cart per user, canonical product/sales-UOM references, quantity changes/removal, optimistic versions, current-price review and exact decimal quantity addition. Cart edits do not create orders. |
| Checkout | Customer billing or active delivery address, delivery/pickup, requested date, required PO/reference, agreed payment terms and notes. The server rechecks current prices, account status, publication, terms and address ownership. |
| Order creation | Creates canonical `sales_orders` / `sales_order_lines` through the Step 5 service; source=ecommerce, canonical customer and assigned executive. Ordinary orders confirm and run credit checks. Commercial exceptions remain shared draft orders pending review. No separate commerce order table exists. |
| My orders | Customer-scoped shared orders, accepted prices/tax, payment and delivery details, status and safe milestone timestamps. Unsubmitted internal drafts and internal notes/evidence/margins are hidden. |
| Repeat order | Explicitly replaces the cart using a previous confirmed order's canonical lines. Repricing and checkout are separate actions. Removed/unpublished products or changed sales UOMs require manual review rather than silently substituting units. |
| Packaging enquiry | Branding requirements, quantity/unit, required date, optional catalogue product, draft/submission, private image/PDF attachments and account-team response. Staff link an approved same-customer quotation; its customer-safe offer appears in the enquiry. |
| Customer account | Canonical business identity, agreed terms/addresses, credit limit, finance-verified outstanding/overdue with date/freshness, order/delivery history and date-filtered order activity (CSV in browser, in-app on native). |

## First use

1. Sign in as the existing owner/system administrator. Open **Customer Commerce →
   Store settings**, choose a unique storefront code and title, and enable it.
   **Open storefront** opens the public URL. New companies start disabled until
   their administrator configures publication; GET requests do not create stores.
2. In Product Master, maintain active products, categories, sales UOM and
   **Publish to e-commerce**. Add real product images there; under **Catalogue
   images**, explicitly publish the selected image files. Product PDFs and other
   documents cannot be published as catalogue images.
3. Configure e-commerce prices or customer-specific prices in Pricing. A customer
   may have its own assigned price list. Nonstandard lists require actual item
   prices; the service does not invent a fallback price for an empty list.
4. Complete the customer's legal/billing information, delivery addresses, payment
   terms and active assigned sales executive in Customer Master. Finance/authorized
   administration maintains its credit limit and verified balance.
5. In **Users**, create a separate business login with the **Customer** role.
   Under **Customer access**, link that user to the correct existing customer.
   An authorized account administrator may provision the built-in Customer role
   without turning the administrator's own staff session into a customer login.
6. Give the business user their login and storefront URL. General browser login
   sends customer users to their storefront; the mobile home does the same.
   Customers can browse publicly before signing in.
7. Checkout orders appear immediately in **Sales Orders** for the assigned team.
   Commercial exceptions use the existing approval inbox; credit holds still
   prevent fulfilment. Packaging requests appear under **Packaging enquiries**.

No business products, customers, orders or sample invoices were inserted into the
application database. Existing credentials are preserved. Browser tests seed only
the dedicated test database. 

## Ordering and account boundaries

**Stock indicator:** the warehouse stock service is not implemented yet. Every
catalogue item therefore says **Availability to be confirmed**, with unknown
quantity. A product being published or having a reorder level is not evidence of
available stock. Checkout creates demand; it does not reserve inventory or
promise stock availability. Warehouse integration must replace this unknown
indicator with canonical available-to-promise values and recheck at allocation.

**Invoices and financial statements:** invoice/receipt posting and the receivables
ledger belong to the Finance milestone. Customer API responses explicitly mark
invoice documents unavailable, with unknown outstanding invoice count. The UI
shows this state, rather than fabricated invoices or a misleading zero balance.
Verified outstanding/overdue comes from Step 5's finance-verified credit position
and is labeled with its as-of date and freshness. These opening/verified amounts
are not invoice records. The downloadable **order activity statement** is labeled
separately from a receivables statement. Future Finance integration must expose
its canonical invoices/ledger here; it must not create a storefront-only ledger.

**Delivery:** statuses derive from the same SO lifecycle and its evidenced
handoffs. This milestone does not create a second delivery/dispatch database,
tracking-provider integration or signed proof of delivery. Requested delivery
dates are preferences until the account team schedules fulfilment.

**Payment and delivery charge:** checkout uses agreed customer payment terms and
currently records zero delivery charge. It does not capture card/UPI payments or
add a payment gateway. Payment gateway integration and a configurable shipping
rate service would be separate scoped work; no client can submit its own price,
manual discount, delivery charge, approval or credit override.

## Security and consistency

- All portal identity is resolved from active user/company + active immutable
  CustomerAccess mapping. Mapping another customer ID in a request is forbidden.
  Link revocation blocks reads as well as writes. Blocking the customer disables
  new ordering while preserving access to existing order/account history.
- Multiple contacts mapped to the same business can see that business's shared
  orders and enquiries; carts remain personal to the individual login. A login
  cannot be reassigned to another business; provision a separate login instead.
- Portal/public DTOs whitelist customer-safe pricing fields. Costs, margins,
  commercial-rule traces, credit exception fingerprints, staff notes, audit
  actors and warehouse evidence never enter portal responses.
- A customer cannot call internal sales, master, pricing administration or
  storefront administration endpoints. Internal staff can preview the public
  catalogue but do not impersonate a customer through a client customer selector.
- Cart changes, checkout, access/publication settings and enquiry decisions use
  the shared company transaction boundary, optimistic versions and actor-scoped
  idempotency receipts. Checkout binds its price token to the current cart,
  customer/account version, store version, company date and pricing result using
  an HMAC. Changed terms/prices need explicit review before retrying checkout.
- A lost checkout acknowledgement retries the same command and returns the same
  SO receipt. A different command with an old cart version cannot create another
  order. Successful checkout clears the server cart. Confirmation remains visible
  even if a later network read would fail.
- Product images require both active/publication checks and an explicit media
  publication record. Unpublishing a product/image closes its public image URL.
  Image responses use no-store and bypass the image optimizer's persistent cache.
- Packaging files are private, magic-checked PNG/JPEG/WEBP/PDF, up to 10 MB each,
  five per draft. Content hashes deduplicate retries. Submission locks attachments;
  authenticated downloads check company/customer/enquiry ownership. Staff review
  uses its own role-guarded endpoint. Native users can capture/upload a branding
  photo; browser users can upload PDF artwork.
- Browser mutations keep the existing Origin checks, JSON/multipart bounds and
  HTTP-only sessions. CSV export escapes spreadsheet formula prefixes, caps the
  period at 366 days and rejects exports above 10,000 orders.

Cart editing, pricing, checkout and file upload require connectivity. The cart
persists on the server across devices, refreshes and signout. It is not an offline
checkout queue. Staff Step 5 offline order drafts remain their separate workflow.

## Persistence and APIs

Migration `a3bac2b14a30` adds six supporting tables: store settings, customer access,
product image publication, carts, packaging enquiries and enquiry attachments.
The canonical Step 5 SO tables and Step 3 pricing engine remain authoritative.
`customer_checkout` is a private service option; it independently revalidates the
mapped identity and assigned executive rather than trusting the caller's customer
or creating a privileged impersonated user.

Public catalogue endpoints: `/api/v1/public/stores/{slug}` and its `categories`,
`products`, `images/{id}` routes. Customer endpoints: `/api/v1/portal/me`, `price`,
`cart`, `cart/quote`, `checkout`, `orders`, `orders/{id}/reorder`, `account`,
`statement` and `enquiries`. Staff endpoints are under `/api/v1/commerce/admin`.
Browser calls use the existing `/api` proxy; native calls use the same shared
TypeScript client against the API directly.

## Verification

Validation passes: 111 API tests, 20 shared/client tests and 39 browser workflows (38 regression scenarios plus the administrator onboarding case), web/mobile lint and TypeScript, the optimized web production build and Android/iOS Hermes exports. Alembic reports no model drift; Python dependencies are consistent. Live API/browser checks pass on ports 9001/4000. API scenarios cover customer
isolation, authorized account provisioning, private/public media, server pricing,
price-change rejection, shared SO creation, duplicate retries, immutable mappings,
revocation/blocking, internal-draft privacy, sales-UOM changes, delivery address
ownership, enquiry files/quotation links, verified balances and CSV safety.
Browser tests exercise public catalogue/search/images, customer checkout/reorder,
a lost acknowledgement, packaging quotation response, account CSV and narrow
viewport/signout. Native physical-device checks remain in
`docs/MOBILE-DEVICE-CHECKS.md`; JS/Hermes export is not device acceptance.




Step 11 integration: once company Finance is activated, source transactions feed
the shared accounting ledger. Sales credit checks use live ledger balances; issued
customer invoices, statements, COD receipts and canonical procurement payments are
connected to their operational records. The earlier verified-position and handoff
boundaries above describe behavior before activation. See [Finance](STEP-11-FINANCE.md)
for opening-balance controls and the current accounting workflow.
