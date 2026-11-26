# Shared form dialogs

The reference-style form design now extends beyond the original Organisation Unit, User and Role pilot. Thirty additional dialogs explicitly adopt the same shared component and stylesheet. All adopted modal forms now inherit one compact layout from the shared component; individual modules cannot select a wider variant. This is a frontend change: existing fields, schema validation, permissions, payloads, API calls, idempotency, version checks and workflow actions remain in their owning modules.

## Presentation

All adopted forms share rounded modal corners, a compact header and close control, uppercase labels with adjacent required markers, consistent controls and helper text, and a separated sticky action footer. Secondary actions appear before the primary submit action. Existing action labels and disabled conditions are retained. Native dialog focus containment, Escape handling, focus restoration and busy-state disabling remain in place.

The shared component fixes the desktop maximum width at 600px and uses a single field column, matching the supplied reference. There is no `size` property or wide-form CSS variant. `FormRow` provides shared paired-field presentation where already used, and stacks on mobile. Long forms scroll inside the modal; item tables keep their shared horizontal scrolling. Mobile controls and the action footer remain accessible. Searchable reference fields continue to require an existing selection.

## Adoption

- Master data: products, customers, suppliers, warehouses and supporting masters.
- Administration: financial years, numbering sequences, organisation positions and user assignments, and password changes; the original User, Role and Organisation Unit forms use the same underlying layout.
- CRM, pricing, quotations, sales orders, order actions, credit positions and repeat-order profiles.
- Procurement, supplier onboarding actions, warehouse operations, logistics and finance transaction actions.
- Customer service complaints/returns, documents and document categories, tasks, exception rules and approval actions/matrices/delegation.
- Migration project/import/approval forms, storefront business-login and enquiry forms, and business-event automation settings.
- Reverse auction configuration, invitations, qualification, clarification, operational controls and award recommendation.
- The design-system example modal.

Record detail views, audit/report drill-downs and live bidding consoles keep their existing spacious layout. Dialogs containing both detail and editing modes switch to the form design only in their editing mode. Existing inline company-settings and pricing-policy forms remain inline. This rollout does not change the public storefront, login page, or supplier/customer portal page layout.

## Shared components

`apps/web/src/components/ui/form-dialog.tsx` exports:

- `FormDialog`: convenient compact form with a standard Cancel/Save footer.
- `FormDialogFrame`: adopts the shared modal presentation around existing workflow content; accepts existing `RecordDialog` properties and `formAppearance` for mixed detail/editor dialogs.
- `DialogForm`: a native form with a shared body and footer; accepts the existing form attributes/submit handler and a `footer` containing the workflow's existing actions.
- `FormRow`: paired desktop fields that stack on narrow screens.

`form-dialog.css` centrally defines the presentation, scoped to `.ui-form-dialog`. `RecordDialog` defaults to its existing appearance, so unrelated dialogs do not acquire form styling. Existing `SchemaFields`, `FormField`, `ReferenceInput`, `Button` and `FormActions` remain the common controls.

```tsx
<FormDialogFrame title="Create record" onClose={closeEditor} busy={busy}>
  <DialogForm onSubmit={existingSaveHandler} footer={
    <FormActions>
      <Button variant="secondary" onClick={closeEditor}>Cancel</Button>
      <Button type="submit" disabled={busy}>Save record</Button>
    </FormActions>
  }>
    <SchemaFields schema={schema} value={values} onChange={setValues}/>
  </DialogForm>
</FormDialogFrame>
```

Adoption is reversible per consumer: return to `RecordDialog` and the original form layout. No database conversion or backend configuration is involved.

## Verification

Current rollout evidence uses the `artifacts/shared-forms-*` prefix. It includes the production build, browser regression results and a read-only smoke check of the running frontend on port 4000. The smoke check opens and cancels Product, Procurement and User forms, checks desktop/mobile presentation and does not save business records. Visual previews are `artifacts/shared-form-main-*.png`.

The browser regression covers the affected module workflows against the separate test database, including role restrictions, reference validation, saving, cancellation, assignments, transactional chains and auction approvals. `compact-forms.spec.ts` now checks compact administration, Product and Procurement forms, required-field validation, mobile width and footer access. Physical Android acceptance remains a user check; browser viewport checks do not substitute for it.

### Earlier rollout results (before the compact-only correction)

- Workspace TypeScript check, web lint and production build passed (`shared-forms-typecheck.log`, `shared-forms-lint.log`, `shared-forms-build.log`).
- Initial production-browser regression: 74 passed, 1 failed in 14.7 minutes (`shared-forms-browser.log`). The auction-award scenario received the existing explicit `stale room` bid rejection while another supplier's rank changed; its bidding room was not redesigned in this rollout.
- The unchanged auction-award scenario passed separately in 2.6 minutes (`shared-forms-auction-recheck.log`), completing coverage of all 75 scenarios. No bidding logic or auction test was changed to obtain this result. The initial trace is retained as `shared-forms-initial-auction-trace.zip`.
- Main frontend read-only smoke passed (`shared-forms-live.log`); Product, Procurement and User previews include desktop and 390px mobile browser widths.

## Compact-only correction

The earlier wide presentation was withdrawn following user feedback. Width and single-column layout are now defined only in `apps/web/src/components/ui/form-dialog.css` and inherited through `FormDialogFrame`/`FormDialog`. The `size` API was removed from the shared components and all consumers. No module has a local compact/wide choice. Business fields, actions and save logic are unchanged.

Where to see it: Master Data → Products/Customers/Suppliers → Add; Procurement → Requirements → Manual purchase requirement; Administration → Users/Roles/Organisation → Add; and the other adopted modal forms listed above. Existing inline settings and record-detail consoles remain separate from the form presentation.

Correction verification uses `artifacts/compact-master-*`. The live smoke check explicitly verifies that Product, Procurement and User forms all inherit a desktop width no greater than 600px and one grid column, then checks mobile width and cancels without saving business records.

Final compact-only results: **22 browser scenarios passed** in 3.3 minutes (`compact-master-browser.log`). Type checking, lint, production build and the main-port read-only visual smoke passed. Tests cover compact inherited width, one-column layout, native validation, focus restoration, mobile fit, master-data creation/editing, organisation assignments, complaints, finance, logistics, warehouse workflows and auction configuration.
