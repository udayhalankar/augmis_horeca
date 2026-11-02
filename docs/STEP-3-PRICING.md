# Step 3 — Pricing & Commercial Engine

Pricing configuration and calculations live in this project’s shared FastAPI
service. Browser, native, CRM, commerce and sales clients use the same engine.
The original milestone file in `assets/` remains unchanged.

## Delivered scope

| Requirement | Implementation |
| --- | --- |
| Standard, wholesale, key-account and e-commerce lists | Canonical Step 2 price-list headers now have a price type. Effective product/UOM item prices are maintained in Pricing → Price list items. |
| Customer-specific prices | Customer/product/UOM agreements, effective-from/to dates and customer/category discounts. |
| Quantity slabs | Configurable inclusive quantity ranges, optional upper limit, discount or fixed price, scoped to product and optionally customer/price list. Carton quantities use the product’s conversion factors. |
| Commercial controls | Company minimum margin, maximum salesperson discount, cumulative-discount approval threshold, quote validity, minimum order and free-delivery threshold. Product minimum margin remains authoritative when higher. |
| Promotions | Dated product or category discounts, optional customer targeting, priority and deterministic non-stacking selection. |
| Pricing API | Single-line and basket estimates with price source, discounts, tax, margin, approval reasons, effective validity and versioned calculation steps. |
| Browser | Pricing hub, configuration CRUD/search/pagination, commercial-rule editor, basket calculator and calculation trace. CRM, Sales Orders and Customer Commerce screens embed that calculator using their channel endpoints. |
| Native app | Online customer/product/UOM price enquiry with quantities, salesperson discount, tax, margin and approval/order checks. Configuration administration and multi-product basket editing remain in the browser. |

## Start using pricing

Open `http://127.0.0.1:4000/pricing` with the existing owner login.

1. Review **Commercial rules**, including margin floors and salesperson limits.
2. Review the shared **Price lists** and assign customers to the appropriate list.
3. Enter **Price list items**, then optional customer prices/category discounts,
   quantity slabs and promotions.
4. Use **Price enquiry** to check a customer and one or more product quantities.
   CRM, Sales Orders and Customer Commerce offer the same enquiry directly.
5. On mobile, choose **Price enquiry** from the home screen or a commercial module.

Seeding installs missing STANDARD, WHOLESALE, KEY_ACCOUNT and ECOMMERCE headers
without replacing existing headers, prices, rules or customer assignments. It
does not invent commercial item prices, products, discounts or promotions.
The initial policy uses minimum margin 0%, maximum salesperson discount 0%,
approval threshold 100%, seven-day quote validity, minimum order 0 and an unset
free-delivery threshold. Review these defaults for the business before use.

## Price and UOM conventions

Product `standard_cost` and `standard_selling_price` are **tax-exclusive per base
UOM**. Price-list items, customer prices and fixed-price slabs explicitly specify
their price UOM. A calculation defaults to the product’s sales UOM; callers can
select its base, purchase or sales UOM. The engine converts through base quantity.
Requested quantities must respect the selected and base UOM decimal precision.

For example, base UOM EA, sales UOM CTN and sales conversion 12 means one carton
contains 12 base units. A standard selling price of 100 per EA becomes 1,200 per
carton. A list item of 1,100 per CTN is an explicit carton price.

Quantity slabs use inclusive bounds: `1–5`, `6–20`, `21+` are three records with
minimums 1, 6 and 21, upper bounds 5, 20 and blank, and carton UOM. Arbitrary ranges
and gaps are allowed. Eligibility converts the order quantity to the slab UOM.
In baskets, quantities for the same product are aggregated across lines and UOMs
before slab selection, so splitting a line cannot change slab eligibility.

## Deterministic calculation order

1. Select the explicit list override for a permitted simulation; otherwise use
   the customer’s assigned list, then the channel default. CRM/sales use the
   default HORECA list, commerce uses the e-commerce default. Customer assignments
   and customer agreements apply consistently across channels.
2. Select an effective customer/product/UOM agreement, otherwise an effective
   item price in that list. Unit preference is requested UOM, product sales UOM,
   base UOM, then purchase UOM. Conversion supplies equivalent requested-unit rates.
3. If no unit price exists, standard-type lists (or no selected list) can use the
   product’s positive standard selling price. Other list types require an explicit
   item price; they do not silently use a standard price. An explicit item price
   of zero is allowed and remains subject to margin and order checks.
4. Apply the closest matching customer/category discount unless a customer/product
   agreement supplied the base price. An agreement replaces the category discount.
5. Apply one matching quantity slab. Customer scope takes precedence, then price
   list scope. A fixed slab price may reduce the current price but cannot raise it.
6. Apply one eligible promotion: highest priority, then greatest discount, then
   stable UUID ordering. Category targeting includes active ancestors. A targeted
   promotion applies only to its customer. Promotions do not stack with each other.
7. Apply the requested salesperson discount. Successive percentage discounts are
   multiplicative, never added together. Slabs/promotions can improve an agreement.
8. Calculate tax, gross margin and approval conditions, then basket thresholds.

Dates are inclusive and evaluated using the company timezone. A blank effective
boundary is unbounded; promotions require both dates. Active rules with overlapping
date/quantity ranges in the same scope are rejected. Different promotion campaigns
can overlap because the winning promotion is explicitly defined above.

Quotes expire at the earlier of the configured validity date or the ending date
of an applied rule. The result is an estimate, not a price lock or approval.
Future document writers must recalculate and enforce commercial decisions when
posting rather than trusting a browser/native result, client totals or rule IDs.

## Tax, rounding and approval semantics

All arithmetic uses Python Decimal with sufficient intermediate precision. Unit
rates round to four decimal places after each pricing step using ROUND_HALF_UP.
Line amounts and tax round to the company’s configured tax/amount precision.
Serialized decimal results are strings. Clients format them for display and do
not reproduce commercial calculations.

GST uses the active linked tax code’s configured rate, otherwise the product GST
percentage. Company GST disabled or customer explicitly marked exempt yields zero.
The response identifies this treatment. This milestone does not infer tax
jurisdiction, split CGST/SGST/IGST, determine export treatment, validate exemption
eligibility, or calculate tax on delivery charges. Such transaction tax handling
must be added with the relevant finance/document workflows.

Gross margin percentage is `(final unit rate − converted standard unit cost) /
final unit rate × 100`, using unit economics before currency-total rounding. Margin
amount is the rounded line net less rounded line cost. A zero final rate has no
defined margin percentage and requires approval when its cost or margin floor is
positive. The enforced floor is the greater of product and company minimum margin.

Approval is required for a price below that floor, a requested salesperson
discount above the company maximum, or cumulative discount above the configured
approval threshold. Threshold equality is allowed; checks use unrounded ratios.
Flags and reasons are returned even to owners: this API does not grant approval.
The central approval workflow and actual quote/order posting belong to their later
milestones. No client-supplied approval or total field is accepted as pricing input.

Minimum order and free delivery compare the **full basket’s net subtotal before
tax and delivery**. Single-line price responses explicitly report that basket
checks have not been evaluated. Basket responses include threshold amounts,
eligibility and `can_proceed`; unmet minimum order blocks proceeding. An unset
free-delivery threshold returns unknown eligibility, and zero makes all basket
subtotals eligible. Actual delivery fees are outside this milestone; the total
is labelled `total_before_delivery`.

## API and integration contract

| Route | Purpose |
| --- | --- |
| `GET /api/v1/pricing/catalog` | Permission-aware configuration schemas |
| `GET/POST /api/v1/pricing/{resource}` | List/create price-items, customer-prices, category-discounts, quantity-slabs or promotions |
| `GET/PUT /api/v1/pricing/{resource}/{id}` | Read/update a versioned rule |
| `GET/PUT /api/v1/pricing/policy` | Company commercial policy |
| `POST /api/v1/pricing/calculate` | Customer + product + quantity → single-line price |
| `POST /api/v1/pricing/basket` | Whole-basket pricing and order thresholds |
| `POST /api/v1/{crm,sales,commerce}/pricing` | Channel single-line entry points into the same service |
| `POST /api/v1/{crm,sales,commerce}/pricing/basket` | Channel basket entry points into the same service |

Configuration CRUD uses the canonical product, customer, category, UOM and
price-list UUIDs from Step 2. Foreign-company and inactive reference selections
are rejected. Codes, names, product/customer tables and pricing formulas are not
duplicated per module. Shared TypeScript client methods and generated OpenAPI
types are available in `packages/api-client` for every interface.

A minimal request (IDs come from Master Data):

```json
{
  "customer_id": "CUSTOMER_UUID",
  "product_id": "PRODUCT_UUID",
  "quantity": "6",
  "channel": "sales",
  "salesperson_discount": "0"
}
```

The result includes UOM/base quantity, selected price list and source, initial
and final unit price, gross/discount/net/tax/total, standard cost and margin,
minimum margin, approval reasons, calculation time, quote expiry and applied steps.
Product, customer, list, policy, company settings, tax code and applied-rule
versions identify the configuration used. Basket requests replace the product
fields with a `lines` array and accept up to 100 lines.

## Permissions, consistency and operations

`pricing.view` permits internal staff enquiry and configuration reads;
`pricing.manage` controls commercial configuration and shared price-list headers;
`pricing.simulate` allows date and price-list overrides. Owners, system admins and
catalog/pricing admins manage pricing. Sales, sales managers, operations, finance,
customer service and auditors receive appropriate read/enquiry access. Sales
managers can simulate. External Customer/Supplier roles do not receive unrestricted
pricing access; customer-portal identity binding is a later commerce workflow.
Channel wrappers additionally check their module permission, and commerce requires
the product’s publish flag. Inactive products/lists/UOMs/tax codes and blocked or
inactive customers cannot be priced as live business records.

An explicit date or list override marks a simulation. Simulations cannot pass the
basket’s live `can_proceed` check; live repricing is required. There is no offline
pricing fallback. The native screen clears results when inputs change and freezes
inputs while calculating. Browser results are also cleared on edits.

Configuration edits take an exclusive company transaction lock before overlap
checks, use version conflict checks, and commit with audit snapshots. Pricing
calculations take a shared company lock. Master-data and company-setting writers
use the same ordering, so calculations cannot mix concurrent configurations.
Product UOM edits cannot orphan active pricing rules or make quantity slabs
overlap through changed conversion factors. Reference-loading form controls keep
existing selected IDs valid while their labels are loading.

Alembic migration: `96a932cfbbc7_pricing_and_commercial_engine.py`. From `services/api`:

```powershell
./.venv/Scripts/python.exe -m alembic upgrade head
./.venv/Scripts/python.exe -m app.seed
./.venv/Scripts/python.exe -m pytest -q
```

No new JavaScript or Python dependency is required for Step 3. The application
continues using local PostgreSQL, browser port 4000 and backend port 9001.
Verification uses this project’s separate test database and temporary browser-test
servers. Physical native-device acceptance remains in `MOBILE-DEVICE-CHECKS.md`.

## Verification results

- 59 PostgreSQL-backed API/service checks, including concurrent overlap rejection,
  consistent reader/writer snapshots, UOM conversions, dates, precedence, approvals,
  basket aggregation, tenant boundaries and Step 1/2 regressions.
- 20 browser workflows, including all three channel calculators, pricing edits,
  conflict recovery, commercial limits, role restrictions and mobile browser layout.
- 9 shared client/queue checks. Total automated checks: **88 passing**.
- Browser/mobile/shared ESLint and TypeScript checks; production Next.js build;
  Android and iOS Hermes bundle exports; Alembic schema comparison; `pip check`.
- Live owner sign-in/out, six pricing configuration areas, all four price-list
  types and pricing/calculator pages verified on ports 4000/9001.

The browser suite was run again without concurrent bundle/build jobs after a
cold development-route redirect exceeded its five-second assertion under build
load. The full final browser run passed. Native exports validate packaging;
physical Android/iOS interaction and signed application distribution remain
separate acceptance tasks.
