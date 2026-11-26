# Browser design foundation

Open `/design-system` (Component guide in the administrator navigation) to review
the actual shared components. The previews do not create business records.

## Source of truth

- `apps/web/src/app/design-system.css`: colors, spacing, control heights, radii,
  forms, tab states and tables. Imported once, after workflow styles.
- `apps/web/src/components/ui/workspace-tabs.tsx`: controlled, permission-filtered
  tabs with selected state, linked panels, arrow keys, Home/End and mobile scrolling.
- `ui/form.tsx`: FieldLabel, Button and FormActions. Required markers stay inside
  the label text. Checkboxes sit beside their text.
- `components/masters/schema-form.tsx`: shared schema-driven fields, lookups,
  repeated rows, validation and form grids. Use this renderer for business forms.
- `ui/data-table.tsx`: DataTable for native table contents; RecordTable for arrays
  of headings/cells. Both provide the same scroll container and table styling.
- `ui/panel.tsx`: common content card.
- `ui/table-header.tsx`: table title on the left and that table's creation action
  on the right, directly above the filters and records.
- `ui/record-dialog.tsx`: shared modal for create/edit/action forms. Uses native
  dialog focus containment, an inert background, Escape and explicit close,
  trigger focus restoration, scroll containment and disabled controls while saving.

## Apply consistently

Use tabs to select record tables. Each table owns its relevant creation action
in TableHeader; do not show a second menu of unrelated creation actions. Open the
related form in RecordDialog and keep the list mounted underneath, preserving its
search, filters and page. Put request errors and save feedback inside the dialog
while it is open. Successful saves refresh the backing list; existing document
workflows can then open their saved document or continue editing attachments.

Keep navigation left aligned and record actions right aligned. Preserve existing
workflow labels and permission rules. Use FormActions below fields, with a border
and consistent spacing. Primary actions belong last; secondary actions precede
them. Keep native input required/disabled attributes and accessible labels.

New modules should import these components. Module CSS should describe business
layout, not redefine shared labels, checkboxes, table density or tab appearance.
Existing legacy class names retain compatibility styling while being migrated.

## Adoption

Logistics, procurement, supplier portal, warehouse, CRM, sales and storefront administration
share WorkspaceTabs. Logistics, procurement and warehouse use RecordTable. Master data,
administration, pricing, CRM and sales tables use DataTable. Schema-driven forms
across these modules and supplier registration share FieldLabel and form styles.
Supplier review and storefront settings use the common action footer.

Record dialogs are used for logistics deliveries/runs/POD/finance actions,
procurement/supplier actions, warehouse operations,
master data, administration records, pricing rules, CRM records, sales documents,
credit/repeat profiles, supplier reviews and commerce account/enquiry forms.
Warehouse has one New warehouse operation button on its operations list, with an
operation-type selector inside the modal. Read-only/source-backed tables do not
invent creation actions. Standalone settings and public registration remain page
forms because they are not record-list editors.

This foundation applies to the browser application, including mobile browser
layouts. Native Expo screens have their own components and have not been restyled
by this change.


## Searchable record references

`ReferenceInput` is the shared browser autocomplete; `NativeReferenceInput` supplies
its mobile equivalent. All schema reference fields, CRM account selection, native
pricing selection and customer delivery-address selection use these controls.
One textbox searches live authorized records as the user types and presents an
inline results list. Selecting a result fills that same textbox. There is no
separate search box and native select. Fields with multiple references display
removable chips and support adding the next value from the same input.

Typing edits the selection into an explicit unfinished state; it does not retain
the old record ID. Text must be selected from an existing result, even when it
exactly matches a record or looks like a UUID. Empty optional fields are allowed;
nonempty unfinished fields show a validation message and cannot be submitted.
Browser forms use native validity, and the common API client and offline-order
queue reject unfinished reference drafts before sending/persisting them.

The component preserves authorized lookup endpoints, search debounce, pagination,
existing-value hydration, inactive-record display, keyboard arrows/Enter/Escape,
clear/reselect and accessible labels/listbox relationships. Requests that finish
out of order cannot replace current results. Ordinary status/decision enums keep
their existing controls; they are not record-reference searches.


Autocomplete verification: all 55 browser E2E tests, 35 shared/client tests and
15 commerce API regression tests pass, along with web/mobile lint, TypeScript,
web production build and Android/iOS JavaScript/Hermes exports. Browser checks
cover keyboard selection, Escape inside a modal, rejecting unmatched optional
fields, editing a previous selection, clear/reselect, removable multi-select
chips and mobile-width overflow. Physical-phone touch acceptance remains pending.


## Finance adoption

Step 11 uses WorkspaceTabs, TableHeader, RecordTable, RecordDialog, SchemaFields,
FieldLabel, Button and FormActions. Customer/supplier/bank/document references use
ReferenceInput through the shared `fin-` resolver on browser and NativeReferenceInput
on mobile. Only the active list exposes its related creation action. Forms open
in a modal; approvals, allocations and tax verification open from the selected
record. Credit-note quantities are presented against named original invoice lines,
without requiring users to type internal IDs. Concurrency versions are managed by
the client and never entered by a user.

## Data migration adoption

Step 20 reuses WorkspaceTabs, TableHeader, RecordTable, RecordDialog, SchemaFields,
FieldLabel, Button and FormActions. Project, import and review forms open from their
relevant table or selected record. Import-batch validation has one modal with the
commit/withdraw actions and CSV report. The project version and command replay key
remain client-managed. Cutover evidence and independently supplied opening controls
are business fields; database IDs are not entered by users.

## Customer service adoption

Step 12 uses WorkspaceTabs, TableHeader, RecordTable, RecordDialog, SchemaFields,
FieldLabel, Button and FormActions. The Cases table owns its Register complaint
button. Selected-record actions open their form in the shared modal. A selected
order displays its customer, delivery address, item quantities and invoices.
Affected items and RMA quantities are chosen from that order. Authorized return
items, receipts, original invoices, posted case refunds, products and bins use the
same single-input autocomplete, including in native forms. Internal IDs and
concurrency versions are not typed into forms. Customer views use public case
history and exclude internal costs, locations, investigation findings and mail logs.

## Customer service adoption

Step 12 uses WorkspaceTabs, TableHeader, RecordTable, RecordDialog, SchemaFields,
FieldLabel, Button and FormActions. The Cases table owns its Register complaint
button. Selected-record actions open their form in the shared modal. A selected
order displays its customer, delivery address, item quantities and invoices.
Affected items and RMA quantities are chosen from that order. Authorized return
items, receipts, original invoices, posted case refunds, products and bins use the
same single-input autocomplete, including in native forms. Internal IDs and
concurrency versions are not typed into forms. Customer views use public case
history and exclude internal costs, locations, investigation findings and mail logs.

## Central approval centre adoption

Step 13 uses the shared tabs, table header, record table, modal dialog, labels and form actions. Each list owns its relevant create action. Staff, territory, role and master/price references use the same single-input autocomplete; the engine rejects unknown references. Decision forms open from the selected approval detail and retain validation feedback inside the modal. Browser and native decisions share API types and labels.

The shared FormField wrapper places a native control beside a separately associated FieldLabel. This preserves accessible names for selects and keeps the required marker outside the control content.

### Step 14 adoption

Tasks & Exceptions uses WorkspaceTabs, TableHeader, RecordTable, RecordDialog,
FormField and the single searchable ReferenceInput. Table creation stays above
the relevant table; exception tasks are source-generated. The AppShell has a
personal unread-notification link. Mobile uses NativeReferenceInput and a shared
DueDateInput for ordinary local dates/times without entering UTC offsets.

### Step 15 adoption

Document centre uses WorkspaceTabs, TableHeader, RecordTable, RecordDialog,
FormField and searchable ReferenceInput for categories and related records.
RelatedDocuments is the shared entry point from master and transaction details.
Upload/create actions remain above the relevant table and open in the common
modal. The mobile centre uses NativeReferenceInput and the existing mobile UI.

### Step 16 adoption

Control Tower uses WorkspaceTabs, FormField, FormActions, RecordTable and RecordDialog. Responsive KPI buttons reuse panel styling, provide visible keyboard focus, and open the definition and source records. Period and current-date scope remain visible.

### Step 17 adoption

Reporting uses WorkspaceTabs for functions, the common searchable ReferenceInput for entity/role filters, FormField for dates/grouping, TableHeader with export actions on the right, RecordTable for results/groups, and RecordDialog for record details. Totals and groups come from the server. Native screens use NativeReferenceInput and existing mobile UI components.
