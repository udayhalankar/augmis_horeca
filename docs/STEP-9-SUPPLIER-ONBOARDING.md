# Step 9 — Supplier Registration & Onboarding

Supplier intake, compliance evidence, procurement review, finance validation,
approval, activation and revalidation share the existing FastAPI service and
canonical Supplier Master. Browser and native mobile screens use the same
workflow and permissions. Browser remains on **4000**, API on **9001**, and the
database is the existing local PostgreSQL installation. No sample suppliers or
business applications are added to the application database.

## Open the workflow

Sign in as the existing owner and open **Supplier onboarding** in navigation,
or http://localhost:4000/onboarding. It is also linked from Procurement.

1. Open **Registration settings**. Choose a company-specific registration code
   (public URL slug), title, validity period and expiry alert lead time. Enable
   public registration and save. New companies start with registration disabled.
2. Maintain **Supporting masters → Supplier categories**. The public form uses
   these shared, active supplied-product categories. Empty category masters must
   be configured before suppliers can complete their applications.
3. In the **Supplier self-registration** card, select **Open supplier registration
   form**. Suppliers select **Start supplier application** to enter their details
   and upload documents; no staff login is required. Share the displayed
   `/supplier-registration/<registration-code>` URL using the address where your
   suppliers can reach the application. The application does not send invitations,
   emails or SMS automatically.
4. Assign real staff to the procurement manager, finance and owner/system admin
   roles. Procurement review, finance validation and final approval require
   **three different authorized users**. Do not share one administrator login
   between reviewers.

In the mobile app, internal users open Procurement → Supplier onboarding.
Applicants can open **Supplier registration / resume** from the login screen,
enter the registration code and complete the same application. Linked suppliers
see onboarding status and revalidation controls in their Supplier portal.

## Scope covered

| Milestone | Implemented behavior |
| --- | --- |
| 9.1 Public registration | Tenant-specific registration URL, private application recovery key, resume/status view, draft/submission workflow and persistent rate limiting. No public user, role or approval grants. |
| 9.2 Company details | Business/legal names, registration number, registered address, contact person, email, phone and lead time. |
| 9.3 GST/PAN/registration | PAN and GSTIN syntax checks, matching PAN component, GST registration declaration and registration evidence. Non-GST registration requires a declaration. |
| 9.4 Bank details | Bank, account holder, IFSC and encrypted account number; masked applicant display and permission-controlled, audited finance reveal. |
| 9.5 Product categories | Multiple active supplied-product categories from the existing supplier-category master; activation uses the same canonical category links. |
| 9.6 Compliance documents | PAN, registration, bank proof, compliance evidence and GST certificate when registered; optional catalogue. PDF/PNG/JPEG, 10 MB maximum each, signature checks, encrypted private storage, SHA-256 and optional expiry. Replacement retains superseded evidence. |
| 9.7 Document verification | Current-version evidence decisions with reviewer, reason and audit history. Finance verifies bank proof; company/compliance reviewers verify the other documents. |
| 9.8 Procurement review | Required current verified documents, capability/contact/company verification reference, duplicate candidates and explicit canonical supplier linking. |
| 9.9 Finance validation | Independent reviewer, verified bank proof, company/bank validation reference and accept/return/reject decisions. |
| 9.10 Approval | Third reviewer, approval evidence and validity bounded by company policy and all current document expiries. |
| 9.11 Activation | Approved applications create one Supplier Master or update the reviewed existing supplier; controlled legal/category/bank data comes from the reviewed application. |
| 9.12 Revalidation/expiry | Durable enrollment validity, paginated live expiring/expired alerts and staff/supplier revalidation applications. New production sourcing is checked synchronously. |

Identifier checks validate format and consistency; they do not query GST,
company-registration or bank networks. Reviewers must perform real independent
verification and record its evidence reference. A file signature check is not
malware scanning; connect production malware scanning before accepting untrusted
documents in an internet-facing deployment.

## Workflow and decisions

```text
Draft → Submitted → Procurement reviewed → Finance validated → Approved → Active
               ↘ Changes requested → edit/replace → Submitted
               ↘ Rejected
```

The applicant first saves company/bank details, uploads the required evidence and
submits. Every current document, including an optional uploaded catalogue, must
be verified before procurement review. Expired documents cannot be verified.
Bank proof requires finance authority. A submitted application is locked to the
applicant until a reviewer returns it for corrections.

Procurement review and finance validation each require a note and an independent
verification reference. The same person cannot perform both. Final approval
cannot be performed by either preceding reviewer. Activation is a separate
authorized action and rechecks document validity, category activity, canonical
identity and supplier blocks. Approval alone does not activate a supplier.

Reviewers can return an open submitted/reviewed/approved application for
corrections. Editing details resets earlier document decisions and staged
reviews. Uploading a replacement retains the prior file as superseded evidence.
Rejected applications remain available as history; revalidation can start a
fresh application for a linked supplier.

History is append-only at PostgreSQL level. Events retain company-detail and
document/version snapshots, reviewer decisions and reasons. Full account
numbers and decrypted bank proof are not copied into event snapshots or command
receipts. Financial details retain the existing permission restrictions.

## Canonical identity and production sourcing

Intake records are **not suppliers**. They cannot be selected for production
RFQs or POs. Activation checks PAN, GSTIN, business name and email against the
company's Supplier Master. A duplicate must be resolved through an explicit,
evidenced link to the existing legal supplier before review/approval. Activation
rejects unresolved duplicates and never silently merges businesses.

An activated application creates/updates the standard `suppliers` row and its
category links. RFQs, supplier quotations and POs continue to reference that
same supplier ID. Reviewed company identity, contacts, categories and bank details
cannot subsequently be changed through Master Data; start revalidation instead.
Existing blocking/deactivation controls continue to apply.

Production supplier checks run on RFQ creation/distribution, supplier quotations,
award processing, PO creation, PO submission and PO approval. Suppliers must be
active and approved. Enrolled suppliers must additionally have an active
approved enrollment valid on the current company date. A validity date remains
usable through that date and expires on the following date.

Explicitly approved Supplier Master records remain trusted administrator
approvals, including existing legacy accounts. Directly creating or changing a
master to approved requires `onboarding.approve` as well as Supplier Master
management authority; procurement master managers cannot grant themselves
approval through the master form. This administrator path supports trusted
imports without inventing compliance evidence. Use the full application workflow
when staged verification is required. Procurement can enroll these suppliers by
starting revalidation. Once enrolled, validity checks and reviewed-field
protection apply. Pending/blocked/inactive suppliers remain ineligible. Trusted master approval is
an explicit administrator decision; it does not claim that an onboarding
application or independent document reviews took place.

Expiry prevents **new production RFQs/POs**. It does not prevent receiving an
already-approved commitment or recording its invoice/settlement, preserving the
Step 8 purchase chain and physical inventory audit. Explicit supplier blocks
continue to follow the existing procurement/WMS restrictions.

## Revalidation and alerts

The onboarding workspace lists expiring and expired enrollments, supplier code,
validity, days remaining and current production eligibility. Alerts are derived
from persisted validity using the company's timezone every time they are read;
there is no scheduler-dependent gap in enforcement. Alert pagination supports
more than 25 due suppliers. These are in-app alerts, not outbound reminders.

Procurement can start revalidation from the active application or an expiry
alert. A linked supplier can start it from the Supplier portal. Only one open
revalidation application is allowed for a canonical supplier. Revalidation
prefills the prior company details and preserves the encrypted account; new
current documents must be uploaded and reviewed. The prior approved enrollment
remains effective until it expires or a new approved application activates.
Revalidation never changes the canonical supplier ID.

The recovery key must be shared privately when procurement starts an applicant's
revalidation. Open the public application on the initiating browser/device to
retrieve it. Recovery keys are not included in public links. New keys are stored
before sending the creation request so an interrupted acknowledgement does not
lose the applicant's credential. Review existing records before starting a new
command after app termination during an uncertain request.

## Privacy, access and operations

- The applicant receives a cryptographically generated 64-character recovery key. Keep
  it privately; possession grants access to that application. It is distinct
  from a supplier login. The database stores its hash. Browser transport uses
  `X-Onboarding-Key`; keys are never URL query parameters. Browser tab storage
  and native SecureStore retain the initiating device's key for resuming.
- Public registration cannot set company, canonical supplier, user/role,
  reviewer, approval or activation fields. The registration code fixes the
  company; the application key fixes the applicant record. Public downloads
  verify both company and application ownership.
- Staff access is company-scoped. Buyer document reviewers cannot retrieve
  account numbers or bank proof. Bank metadata visibility follows the existing
  bank-view permission; bank proof verification requires finance authority.
- Private file storage uses the configured `UPLOAD_DIR` and
  `DATA_ENCRYPTION_KEY`. Preserve the encryption key and back up private files
  together with PostgreSQL. Documents are downloaded as attachments, not served
  as executable content. Native viewing uses a temporary app-cache file and
  the system share/view sheet, then removes that temporary file.
- Public creation is rate-limited per company/server-observed IP to 10 new
  applications per hour; exact recovery-key start retries do not consume new
  application slots. Uploads are limited per application to 40/hour and 50
  retained document revisions. Behind a proxy, configure a trusted ingress
  policy; a shared server-observed IP shares the registration quota.
- Staff commands use existing transaction locks, version checks and idempotent
  receipts. Applicant edits/uploads/submission use optimistic versions: after
  an uncertain response, refresh status and inspect saved details/documents
  before retrying. Compliance and approval work requires an online connection.
- After activation, create an existing-platform **Supplier-role** login and
  link it to the approved Supplier Master from Procurement → Supplier logins.
  Registration does not turn an unverified submitted email into an authenticated
  supplier identity, reset an existing user's password, or automatically send
  credentials. Login administration remains explicit.

## Migration, verification and native acceptance

Migration `c1aa81cf29d6` follows `c98e4c1a8200`; it adds registration settings,
applications, encrypted-file metadata, enrollment validity, persistent rate
buckets and immutable onboarding events. Run `alembic upgrade head`, then
`python -m app.seed` to refresh built-in role grants without changing passwords.
Refresh the generated API types after API changes.

Automated verification covers public intake, encryption, private documents,
company isolation, review ordering and independence, expired evidence, change
requests, canonical linking/duplicate rejection, protected Supplier Master
fields, supplier-owned renewal, sourcing expiry and receipt continuity.
Shared transport tests check recovery credentials and multipart boundaries.
Browser tests cover public forms/upload, multi-role verification/activation,
portal revalidation and unauthorized requests. All fictitious business records
are confined to the dedicated `_test` database.

Native document picker, file system and sharing modules use Expo SDK 58-compatible
versions. A new development/native build is required to include newly installed
native modules. Android/iOS exports and TypeScript checks do not replace physical
device acceptance; complete the Step 9 checks in `MOBILE-DEVICE-CHECKS.md` before
releasing signed applications. Dependency advisory status remains documented in
`DEPENDENCY-NOTES.md`.


## Verified result

- **145 backend tests**, **29 shared/client tests** and **49 browser workflows** pass.
- Web/mobile TypeScript and lint pass. The optimized Next.js production build
  includes the internal onboarding workspace and public registration route.
- Android and iOS JavaScript/Hermes bundles export successfully with the new
  document modules. Signed native builds and physical-device acceptance remain
  pending.
- Alembic reports no model drift; Python dependencies are consistent. The local
  PostgreSQL migration and built-in role refresh are applied without changing
  existing passwords.
- Live health/auth, onboarding catalog/settings/applications/alerts and browser
  proxy checks pass on **9001/4000**. Production compilation uses the isolated
  build directory, preserving the running development application.
- Regression testing also exposed and fixed a sales credit-position form race:
  new verification waits for the company date before opening. The browser test
  deliberately delays that response and verifies the correct initial date.
- No application business sample data, external invitations or bank payments
  were created. All fictional registration/approval workflows run only in the
  separate test database.

Evidence: `artifacts/step9-api-verified.log`,
`artifacts/step9-full-e2e-verified.log`, `artifacts/step9-build.log`,
`artifacts/step9-mobile-export.log`, `artifacts/step9-types.log` and
`artifacts/step9-lint.log`. Shared/client tests use `npm run test:shared`.
