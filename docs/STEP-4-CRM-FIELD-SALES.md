# Step 4 — CRM & Field Sales

CRM runs on the existing FastAPI service, local PostgreSQL database and shared
TypeScript API client. The browser workspace is **Sales CRM** at
`http://localhost:4000/crm`; the native application opens it from Sales CRM.
The API remains on port **9001**. Original reference assets are unchanged.

## Delivered workflows

| Requirement | Browser | Native Android/iOS | Server behavior |
| --- | --- | --- | --- |
| Prospect directory | Create/edit/search, scoring, CSV preview/import, customer linking | Create/edit, account selection, scoring, customer linking | Separate pre-customer prospects; canonical customers are linked rather than copied. |
| Territory allocation | Allocate/edit/remove executive allocations; prospect reassignment | Allocation records and manager forms | Active shared territories/users; reassignment transfers planned activities and open opportunities, preserving completed visit history. |
| Daily work plan | Visits, follow-ups, repeat-order calls, date filter and route sequence | Work-plan forms and history | Unique planned sequence per executive/day; visit completion closes its plan and can create a follow-up. Sequence orders stops; no map routing service. |
| Attendance | Start Day / End Day with foreground GPS | Foreground GPS Start Day / End Day | Server timestamps, company-local work date, one open day, working hours; an open visit must finish before End Day. |
| Verified visit | Assigned prospect/customer GPS check-in, notes, outcome, next action, follow-up | Same workflow using device GPS | Open attendance required; fresh position, accuracy and Haversine distance validated against manager-set coordinates. |
| Sampling | Product, base-UOM quantity, cost snapshot, outcome and opportunity link | Same field forms | Uses canonical product cost and UOM precision. Converted samples require a linked opportunity for the same account. |
| Expenses | Drafts, receipt upload/download, submission, approval/rejection | Drafts, camera receipt upload, image receipt review, submission and manager decisions | Private authenticated JPEG/PNG/WEBP/PDF files up to 10 MB; submitted/approved amounts locked; no self-approval. PDF review is available in the browser. |
| Targets | Executive/territory periods and sales, collection, visits, new-account targets; actuals | Target forms and actuals | Overlapping targets for the same scope are rejected; CRM derives completed visits and new accounts. |
| Manager dashboard | Period selector, executive activity, conversion, pipeline, weighted pipeline, field costs | Summary and executive cards | Scoped company/executive data; current pipeline is distinguished from activity in the selected period. |
| Opportunity | Prospect-to-visit-to-opportunity workflow; qualified/proposal/negotiation/won/lost | Same field workflow | Expected value, probability, close date and optional visit linkage; CRM price enquiry uses Step 3's shared pricing engine. |

## First use

1. Sign in with the existing owner, system administrator or sales manager.
   Create staff accounts in Users with the Sales Executive or Sales Manager role.
2. Maintain territories in Master Data and allocate them in Sales CRM → Territory
   allocation. Create/import prospects and assign their executive.
3. A manager sets prospect latitude/longitude or the customer's coordinates in
   Sales CRM → Customer coordinates. Field staff cannot set verification reference
   locations. Customer records and their sales executive remain canonical masters.
4. The executive opens **My field day**, grants foreground location access, presses
   **Start Day**, selects an assigned account, and presses **GPS check-in**.
5. Record notes/outcome/next action, optionally schedule a follow-up, and finish the
   visit. Open the prospect record to create an opportunity, work plan or sample.
6. When the prospect becomes an account, create its legal/customer information in
   Customer Master using the same executive and territory, then link it from the
   prospect. Planned activities and open opportunities move to that customer.
7. Expense claimants attach receipts and submit; another manager approves/rejects.
   A rejected claim returns to draft when edited. Rejection requires a reason.

No business prospects, customers or products were inserted into the application
DB as test/demo data. Automated scenarios use the dedicated test database.

## Verification and permissions

- `crm.view`: CRM access and own assigned records; `crm.write`: personal field
  workflows; `crm.manage`: allocation/reassignment, location policy, targets and
  company-wide management; `crm.all.view`: read-only company oversight;
  `crm.expenses.approve`: review another claimant's submitted expense.
- Owner, System Administrator and Sales Manager receive management permissions.
  Sales Executive receives personal read/write; Auditor has read-only oversight.
  Custom roles use these existing permission controls. APIs enforce company and
  executive scope independently of visible navigation.
- Field staff cannot acquire another executive's customer through Customer Master.
  A customer's assignment cannot change during an active visit.
- Default visit radius: **150 m**; maximum reported position uncertainty: **75 m**;
  maximum age: **120 seconds**; at most 15 seconds of future clock skew. Managers
  configure bounded alternatives in Visit settings. Capture/start/end times use
  the server clock; the position's capture time is checked, not used to backdate
  attendance. Android mock-location indicators are rejected by the native client.
- GPS verification checks device-reported location, accuracy and proximity. It is
  not proof against location spoofing. No background location tracking is enabled.
- All writes are audited. Edits carry versions and reject stale changes. Commands
  carry stable IDs with a payload fingerprint; exact retries return the original
  result and a changed payload with the same ID is rejected. Company transaction
  locks serialize commands with master/pricing configuration changes.

## CSV and scoring

Import accepts UTF-8 CSV, at most 1 MB / 500 rows, with exact field headers. The
browser provides a blank template and column list. `name` is required. Classification
is restaurant/cafe/hotel/caterer/other; interest is unknown/low/medium/high. Optional
contact, address, coordinates and monthly-potential fields are validated normally.
Select a shared territory and executive in the import screen. Invalid rows are
shown before committing. The submitted batch commits atomically; duplicate rows
are skipped, including duplicates inside the same batch and repeat imports.

Duplicate detection uses normalized phone, case-insensitive email, or normalized
business name plus address. It is deliberately conservative: records are never
automatically merged. Add distinct addresses to distinguish namesake businesses.
Prospect scoring is transparent: contact channel 20, address 10, territory 10,
contact person 10, interest up to 25, and monthly potential up to 25 (company
currency thresholds 25,000 / 100,000). The detail view shows every contribution.

## Offline notes

The browser and native field-day screens can retain visit-note drafts after
loading the visit. Browser persistence uses localStorage; native uses SQLite.
Drafts are partitioned by company/user and retain their command ID and captured
record version. They remain on that device across signout, visible again only
when that same account signs in. These CRM drafts are separate from the Step 1
personal-note queue, whose existing discard-on-signout behavior is unchanged.

**Save notes on device** records a draft; **Synchronize notes** sends it while
connected. An uncertain response retains the same command for retry. A stale
version stops synchronization and retains the draft. **Review draft** compares
server/device notes and offers explicit replacement or discard. The UI prevents
finishing an open visit while it has pending notes. Attendance and verified GPS
check-ins require connectivity and a fresh location; they cannot be queued or
backdated. Receipt camera previews are temporary until uploaded online. Offline
browser cold starts, queued receipt photos and automatic background CRM sync are
not part of this milestone.

## Metric definitions and remaining integrations

- Completed visits count actual finished GPS visits, by their start date in the
  company's timezone. Marking a work-plan call complete does not create a visit.
- New accounts count converted prospects linked to a canonical customer created
  after that prospect. Linking a pre-existing customer contributes to conversion
  but does not inflate new-account targets. Each customer can be linked once.
- Cohort conversion is the fraction of prospects created in the selected period
  that converted by its end. New accounts converted in the period are a separate
  metric. Pipeline and weighted pipeline show currently open opportunities;
  won/lost opportunities are excluded.
- Sales/collection targets are stored, but **financial actuals remain unavailable**
  until the later Sales/Finance milestones provide posted invoices and receipts.
  The dashboard/targets show this status instead of treating opportunity values as
  sales or inventing collection figures.
- Sampling captures CRM issue cost; it does not post stock movements or accounting
  entries. Expense approval records the manager's decision, not reimbursement or
  a ledger posting. Those integrations belong to Warehouse/Finance milestones.

## Validation

Automated checks cover company/assignment restrictions, duplicate imports, import
rollback, transparent scores, fresh/stale/inaccurate/out-of-radius GPS, attendance
state, customer reference locations, visit follow-ups, command replay/conflict,
concurrent attendance retries, expense files and approvals, target overlaps,
conversion metrics, reassignment history and canonical customer linkage. Browser
checks exercise the corresponding user flows, including offline note capture.

Native lint, types and Android/iOS bundle exports validate build compatibility.
Physical-device GPS/permissions, camera/receipt transfer and suspend/resume remain
manual acceptance checks; see `MOBILE-DEVICE-CHECKS.md`. Signing, APK/IPA builds and
store submission remain outside this local milestone.

Validation completed on 2026-10-30: **76 API tests**, **26 browser E2E tests**
(20 existing workflows plus six CRM scenarios), and **13 shared/client tests**
pass. Web/mobile lint and TypeScript checks pass. The production Next.js build
passes using the isolated `.next-e2e` build directory, leaving the port-4000
frontend running. Android and iOS Hermes bundle exports pass. Alembic detects no
unmigrated model changes and `pip check` reports no broken requirements. The
additive CRM migration `5aaa95ab4e5a` is applied to local PostgreSQL.

Read-only live-service verification is repeatable from the repository root:

```powershell
.\services\api\.venv\Scripts\python.exe scripts/check-crm-local.py
```

This checks the existing local owner's login, CRM catalog/dashboard/field state,
browser proxy and HTTP-only cookies on 9001/4000, then logs out. It reads bootstrap
credentials from `.env`, never prints them, and creates no business records.
The responsive CRM screenshot is generated at
`artifacts/crm-mobile-browser.png` by the browser suite.
