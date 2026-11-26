# Step 15 — Document Management

Open **Documents** in the workspace navigation, or
`http://127.0.0.1:4000/documents`. The API remains on port 9001.

## Upload a linked document

1. Open Documents, Supplier certificates or Customer agreements, then choose
   **Upload document** above the table. Alternatively, use **Related documents**
   in an existing customer, supplier or transaction detail to preselect its link.
2. Enter a title, choose an active category, select the related record type and
   search/select the actual record. Unmatched text is not a valid reference.
3. Choose the file and enter issue date, expiry date and reference as applicable.
   Include a revision note. Categories can require an expiry date.
4. Save. The detail modal shows the related record, metadata, file revisions,
   uploader, dates and audit history.
5. Choose **Upload new version** to renew or correct the file. Each revision has
   its own immutable file metadata and checksum. Download any authorized
   revision without replacing its predecessor.

Supported files are PDF, verified PNG/JPEG/WEBP images, UTF-8 text, DOCX and XLSX,
up to 10 MB. Office containers are bounded and macro-bearing archives are
rejected. Files download as attachments rather than being rendered as active
HTML/SVG. These checks do not claim third-party antivirus certification.

## Business record links

Documents must reference an existing record at upload. The original association
cannot be edited into an unrelated transaction. Supported types include:

- Customer, Supplier, Quotation, Sales Order, RFQ and Purchase Order.
- GRN, Finance Invoice, Supplier Invoice, POD/Delivery and RMA.
- Product, Supplier Application, Sales Expense, Customer Case and Packaging
  Enquiry, so existing evidence can also be discovered coherently.

The common **Related documents** link appears in Customer/Supplier/Product
Master, quotation/SO, procurement RFQ/PO/invoice, receiving/GRN, Finance invoice,
delivery/POD and complaint/RMA details. The list can be filtered by the related
record, category tabs, title, active/archive state and expiry.

Supplier certificates are linked to a Supplier or Supplier Application. Customer
agreements are linked to a Customer. Uploading a certificate does not verify
compliance, activate a supplier or bypass onboarding approval. Submitted supplier
evidence must still follow the existing verification/revalidation workflow.

## Metadata, categories and retention

Document metadata includes title, description, category, related record,
classification, external-sharing state, active/archive state and optimistic
version. File revisions include original sanitized filename, detected content
type, size, SHA-256, issue/expiry dates, reference, uploader and revision note.

Administrators maintain company-specific categories and can require expiry or
deactivate a category for new uploads. Default categories include General,
Supplier Certificate, Customer Agreement, Commercial, Receiving, Invoice, POD
and Return evidence. Changes to expiry belong to a new file revision, preserving
the original certificate/agreement's dates.

Metadata edits require a reason and retain their before/after values in history.
Administrators can archive and restore evidence, subject to source permissions.
There is no document/file hard-delete endpoint. Archiving retains authorized
internal historical downloads and removes external access. Closed case and
expense evidence retain their original source restrictions.

Database triggers reject updates/deletions to file revisions and document
history. Replay-safe upload commands include the file checksum, preventing a
retried request from creating another revision or reusing the same command ID
for different bytes. Upload/version changes use company serialization and
optimistic document versions. A failed database operation removes the newly
written blob; existing revisions are not modified.

## Access control

Permissions are additive constraints, not source overrides:

| Permission | Meaning |
| --- | --- |
| `documents.view` | Read only documents whose related record is also accessible |
| `documents.write` | Add files/versions or metadata within source-write authority |
| `documents.restricted` | Read/write restricted documents, still within business scope |
| `documents.share` | Explicitly share standard current revisions with authorized external participants |
| `documents.manage` | Maintain categories and archive/restore within source authority |

Internal documents are the default. Restricted documents cannot be externally
shared. Customer/supplier/driver users have read-only access only when the
document is explicitly shared and the canonical account/assignment authorizes
the linked record. External users receive the current revision and no internal
history, internal descriptions, revision notes or uploader identities; old
revisions cannot be fetched by guessing URLs. Unlinked accounts,
other companies and unauthorized staff are rejected.

Private blobs are encrypted with the existing application encryption key and
stored under the configured upload directory in company-separated document
folders. Browser responses never reveal storage paths or keys. Downloads check
source permissions and stored content integrity and record an audit event.
Backups must preserve the database, upload directory and encryption key together.

## Existing attachments

**Existing evidence** is a read-through catalogue of Product attachments, expense
receipts, supplier compliance documents, POD images/signatures, complaint evidence
and packaging-enquiry files. It uses their original IDs, company/source access
and verification state. Existing files are not duplicated, renumbered or copied
into an unrelated transaction. Deleted/inactive product evidence remains
unavailable. Use the original workspace for its verification or replacement.

This preserves catalogue publishing, signed POD, supplier compliance and customer
tracking controls. Original source upload endpoints remain available; the common
service handles new general-purpose controlled documents.

## Expiry, notifications and tasks

The Expiry tab separates expired documents from those expiring in 30 days.
The dashboard shows active, archived, expired and expiring counts by record type.
The existing Step 14 document-expiry rule also evaluates active managed
documents against its configured lead window. Each source has one exception
task, and a future-dated replacement revision or archive resolves that condition
on the next successful evaluation.

Assignment, escalation, task views, notifications, email delivery and user
lookups recheck managed-document access. A restricted customer agreement cannot
leak through a broadly visible expiry task or email. Existing supplier-document
and enrollment expiry checks continue independently; renewing an attachment is
not supplier approval. The normal rule scheduler/email enablement applies.

## Browser and mobile

Browser administration uses the shared tabs, tables, form fields, searchable
references and record modals. The mobile app supports search, expiry, existing
evidence, dashboard, file selection, upload, versioning, source links and
authenticated downloads through the device share sheet. Selected/shared temporary
files are cleaned up after normal completion or cancellation. Metadata,
category, archive and external-sharing administration are available in browser.

## India demo and validation

The separate **NexaHORECA India Demo** company contains visibly fictional PDFs
for 11 existing record types, a two-revision customer agreement and a supplier
certificate expiring shortly. All pages identify themselves as demo material.
No real certificate, signature or legal evidence is implied. Existing 200
catalogue images and other operational evidence appear under Existing evidence.

The idempotent script checks the designated demo company and completed opening
cutover before adding files. It uses authenticated APIs and closes its sessions:

```powershell
cd services/api
.venv\Scripts\python.exe -m app.documents.demo
```

It changes no stock, prices, approval outcomes or accounting balances. Artifact
logs for this milestone are under `artifacts/step15-*`. Automated mobile export
does not claim physical-device interaction or signed store builds.

### Recorded verification

- Full API regression: **220 passed** before the final lookup/replay hardening.
  Final focused checks: **23 passed**, covering document controls and the
  existing task engine.
- Full browser regression: **65 passed**, with one document lookup timing out
  against accumulated master data. Filtering now happens in PostgreSQL and
  lookup authorization is bounded per page. All **3 document browser scenarios
  passed** after the correction, including the previously failing scenario.
- All **35 shared checks**, final TypeScript and lint, Next.js 16.4.6 production
  build, and Android/iOS Hermes exports passed.
- Alembic check reports no ungenerated schema changes. Live authenticated
  API9001/web4000 checks pass. The demo has **11 controlled documents and 12
  encrypted revisions**, all checksum verified, plus one generated expiry task.
  Demo inventory and Finance reconcile; provisioning-company Finance stays inactive.
