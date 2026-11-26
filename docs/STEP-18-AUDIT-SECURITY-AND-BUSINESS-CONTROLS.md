# Step 18 — Audit, Security & Business Controls

## Scope and behavior

FastAPI enforces permissions, company ownership, external identities and process
state. Browser/mobile visibility is only a convenience; direct API requests must
pass the same rules. Existing commercial approval rules remain process-specific
and continue through the common Approval Engine.

| Requirement | Implementation |
| --- | --- |
| Create/update/deactivate/status/approve audit | Existing named process events plus PostgreSQL row-change triggers on company-owned business tables with an ID. Tables keyed only by company retain their existing explicit service audit. |
| Before/after values | Database snapshots, including nested data, in the same transaction as the change. Failed/rolled-back changes leave no false success event. |
| Actor/role/date/IP | User ID, role codes at the time of the request, UTC timestamp, peer IP and request ID. Background/direct database work is identified as database/system when no authenticated request exists. Old events retain unknown IP/roles; they are not invented. |
| Audit retention | PostgreSQL rejects UPDATE/DELETE of central audit events. Existing inventory, Finance, approval, logistics, service and document immutability guards remain in place. |
| No hard-delete transactions | Database retention triggers reject business header/master deletion. Committed detail rows are also protected; only permitted draft/unapproved line replacement preserves previous values in row audit and existing revision events; it does not delete transaction identities. |
| Soft deletion/archive | Masters retain active/inactive; controlled documents retain archive; transactions retain their cancellation/reversal workflows. Territory allocation removal now deactivates the record and revokes allocation eligibility. |
| Record locking | Existing row/company `FOR UPDATE` locks, immutable posted documents, version conflicts and command idempotency continue. This is transaction locking, not a long-lived user checkout lock. |
| Authorization | Existing backend company/record/role permissions; own-session controls for all users; managing other users’ sessions requires user-management permission and owner protection. |
| Rate controls | PostgreSQL-backed, atomic per-peer limits for auth and report exports/security changes. Password changes have a separate ten-request/minute cap. Failed login throttling is per account across IPs (five failures, fifteen-minute window). Existing public upload/onboarding/service tracking limits remain. |
| Passwords | Argon2 via pwdlib; new/changed passwords default to 15–128 characters with a small local common/repeated-password blocklist. Existing passwords continue working until changed. No arbitrary scheduled password expiry. |
| Sessions | Short JWT access tokens, hashed rotating refresh tokens, reuse revokes the family, absolute expiry and server-enforced idle timeout. Password changes revoke all sessions; user deactivation/reset already revokes sessions. Permissions are read from the database on requests. Passive identity/unread polling and token rotation do not extend idle activity. |
| Backups | Encrypted project-local PostgreSQL custom archive plus uploads and SHA-256 manifest; isolated restore rehearsal and checksums. Automatic once-daily backup check runs hourly while the API is running and configured. |

## User interface

Browser: **Security** in the account header, or **Administration → Security &
sessions** (`/admin/security`). Users can inspect/revoke signed-in devices and
change their own password. Password change signs out every device. The mobile
home has **Security & sessions** with the same API behavior.

**Administration → Audit history** displays before/after values, actor, recorded
roles, request ID and peer IP. Audit permission is required by FastAPI. Secrets
(password/hash/token/key and bank-account fields) are recursively redacted before
storage. Audit snapshots are privileged business data, not a public feed.

## Backup and recovery

The local `.env` has a generated `BACKUP_ENCRYPTION_KEY`; never put it in source
control or send it in chat. Keep an independent secure copy of this key and the
existing `DATA_ENCRYPTION_KEY` used for business encrypted values. The backup
bundle intentionally excludes `.env`. A database archive alone cannot decrypt
application-level encrypted bank data after losing that separate key.

From `services/api`:

```powershell
.venv\Scripts\python.exe -m app.business_controls.backup create
.venv\Scripts\python.exe -m app.business_controls.backup verify ../../var/backups/<file>.nexabackup
.venv\Scripts\python.exe -m app.business_controls.backup restore-check ../../var/backups/<file>.nexabackup
```

Bundles stay under this project's ignored `var/backups`. PostgreSQL credentials
are passed through the child environment, never the command line/manifest.
`restore-check` creates a randomly named `nexa_restore_check_*` database, restores
with errors fatal, checks schema/company/audit tables and attachment checksums,
then drops only that database. It never restores over the working database.

The daily worker requires the API to remain running; an always-on deployment
must schedule this command independently if the API is routinely stopped. Copy
verified encrypted bundles to separately managed/off-machine storage for disaster
recovery. No external storage account has been configured or written to here.
Backups are not automatically pruned. Production restore/cutover is a separate
controlled operation, including restoration of uploads and the encryption keys.

## Operational boundaries

Production must use HTTPS, appropriate trusted proxy configuration and a database
runtime role that cannot alter/drop tables, disable triggers or act as superuser;
run migrations with a separate deployment role. The local PostgreSQL owner is
retained for local development. Database owners/superusers can disable triggers,
so application audit retention is not a substitute for database administrator
separation or externally retained audit backups. Peer IP is the framework's
transport identity; arbitrary forwarded headers are not parsed by application
code. A Next/reverse proxy may therefore appear as the peer unless trusted
forwarding is configured at the deployment boundary.

Security policy references: [OWASP authentication](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html),
[OWASP session management](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html),
[PostgreSQL pg_dump](https://www.postgresql.org/docs/15/app-pgdump.html) and
[pg_restore](https://www.postgresql.org/docs/15/app-pgrestore.html).

## Verification

- Broad API regression: all 244 pre-existing business tests passed. One new
  password-lock test initially failed because locking a joined User query also
  attempted to lock its outer-joined company; the lock now targets User only.
- All 11 final security tests passed, including immutable audit, recursive
  redaction, role/IP attribution, tenant boundaries, direct SQL retention,
  concurrent rate limits, idle/absolute expiry, passive refresh behavior,
  password change and immediate revocation.
- Sales/procurement regression under the final detail-retention migration:
  all 33 existing tests passed. A typo in the new test helper invocation was
  corrected, and the full security test file was rerun successfully.
- 24 browser tests passed: four new security checks plus master/admin forms,
  audit display, design system, reports and foundation cookie/access/offline
  behavior. Narrow-screen password form screenshot is in artifacts.
- Workspace typecheck, lint, web production build and 35 shared tests passed.
  Android/iOS JavaScript exports passed; these are not signed/device builds.
- Pre-migration encrypted backup restored (292 attachment checksums). Final
  schema `20261123_line_retention` restored into an isolated disposable database:
  two companies and all 294 attachment checksums verified. The temporary
  database was dropped afterward; working data was not overwritten.
- Live API9001 and web4000 smoke checks passed: 112 automatically audited tables,
  112 retained tables, immutable history, authenticated proxy and immediate
  revocation. Only the smoke check's own verification sessions were revoked.

The original development-milestones plan and append-only extended scope were
not changed. Local migrations are applied; production HTTPS, separate database
runtime credentials, off-machine backup copies and recovery-key custody remain
operational deployment responsibilities.


## Readable audit changes

The central audit screen uses the shared audit comparison formatter and common
record dialog. **View changes** shows changed fields with Previous/New values;
creation and removal events show the relevant recorded/removed details. Dates,
yes/no values, decimal quantities and nested address/list details are formatted
for people. Internal IDs, version counters, technical timestamps and request
references are separated under **Technical details**. The default view never
renders JSON. Unchanged values are omitted from the comparison.

Actor names and referenced record names resolve within the audited company;
shared system roles and permission descriptions are also supported. Labels use
current display names; original IDs and original immutable snapshots remain
stored. Missing or cross-company references are shown as unavailable rather
than guessed. Unknown historical actors/IP/roles are not fabricated.

Readable-audit validation: 24 targeted API tests, 41 shared tests and 11 browser
checks passed, including a dedicated narrow-screen comparison/overflow check.
Snapshots and cross-company reference boundaries were verified.
