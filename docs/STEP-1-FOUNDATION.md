# Step 1 — Platform foundation

This expands Step 1 for the agreed browser + Android/iOS architecture. It does
not change the read-only development milestone document in `assets/`.

## Scope

| Item | Deliverable |
| --- | --- |
| 1A Repository | npm workspaces: web, mobile, shared and API client; separate Python API |
| 1B FastAPI | Versioned routes, OpenAPI, request IDs, errors and logging |
| 1C PostgreSQL | User's local PostgreSQL; application and test databases |
| 1D ORM/migrations | SQLAlchemy models and explicit Alembic migration |
| 1E Users/access | Companies, users, roles, permissions, active account checks |
| 1F Sessions | Argon2 passwords, JWT access, opaque hashed rotating refresh tokens, revocation |
| 1G Browser | Next.js + TypeScript, login and responsive app shell |
| 1H Navigation | Permission-filtered sidebar/mobile navigation and backend authorization |
| 1I API checks | Health, migration/database readiness and auth integration tests |
| 1J Mobile shell | Expo + TypeScript + Expo Router, same-account login and modules |
| 1K Shared contracts | OpenAPI-generated TypeScript schemas and shared API client |
| 1L Shared utilities | Navigation, permission helpers, note validation and queue policy |
| 1M Offline baseline | IndexedDB/SQLite queues, account scoping, retries and idempotent server receipts |
| 1N Device baseline | Foreground GPS, photo preview/barcode scan, local notification test |
| 1O Operational controls | Generated local secrets, seed/bootstrap CLI, audit records, login throttling |
| 1P Verification | PostgreSQL integration tests, shared-library tests, browser E2E, TypeScript, lint and bundles |

## Architectural decisions

- One FastAPI modular monolith and one authoritative PostgreSQL database for
  the business. Browser and mobile clients consume the same business services.
- Users currently belong to one company. Business data is scoped by company;
  standard role/permission definitions are platform-wide.
- Roles supply permissions. Neither user names nor client-supplied roles grant
  access. Backend permissions are read from the database on each request.
- Browser session credentials are HTTP-only cookies behind the Next.js API
  proxy. Native refresh credentials use SecureStore; native access JWTs stay in
  memory. Refresh tokens are random opaque values stored as hashes on the server.
- Refresh replay revokes the session family, including its access tokens.
  Sessions have an absolute refresh expiry. Logout revokes the server session.
- The shared API client serializes refresh within a client. Browser Web Locks
  serialize refresh across tabs where supported. Signing in again is the safe
  fallback if an older client replays an already rotated credential.
- Backend migrations, security, company isolation, audit and synchronization
  primitives begin now. They are prerequisites for later business workflows.
- Commercial rules remain server-side. Offline order capture will create drafts,
  not final stock, credit or accounting postings.

## Offline acceptance boundaries

`platform.note` is the foundation command. It proves capture, persistence,
same-account cross-client visibility and duplicate-safe delivery. It does not
pretend to implement CRM visits, sales orders or POD.

Queues keep stable operation UUIDs, original user/company, a client timestamp,
payload, pending/review state and the last failure. The server rejects payload
changes under an existing UUID and rejects account mismatches before writing.
Uniqueness is enforced in PostgreSQL. Network errors retain work. Rejected
commands need review; they are never silently treated as posted transactions.

Native cached sessions support offline note capture after a previous online
sign-in. The backend checks session validity and permissions when connected.
The browser supports offline capture in an already loaded workspace; offline
cold-start support/PWA caching is a later enhancement.

## Verification status

The foundation is implemented. Verified checks:

- 18 PostgreSQL-backed API integration tests.
- 9 shared utility/API-client tests.
- 7 browser E2E checks for authentication, refresh, logout, permission enforcement,
  cross-origin rejection, offline note recovery, and responsive navigation.
- Browser and mobile ESLint and TypeScript checks.
- Next.js production build.
- Expo SDK dependency compatibility after aligning React Native to 0.88.0.
- Android and iOS JavaScript/Hermes bundle exports with Expo SDK 58.
- Alembic schema comparison: no pending schema changes. Python dependency check:
  no broken requirements.
- Live local database readiness and owner sign-in/sign-out through the browser API.

Native device acceptance remains pending: Android/iOS GPS, camera, barcode,
notification permissions and offline force-close checks are listed in
`MOBILE-DEVICE-CHECKS.md`. Signing, EAS cloud builds and store delivery have not
been performed. JavaScript bundle exports are not signed APK/IPA builds.

Eight npm audit dependency entries (two underlying Expo-tooling advisories)
remain open; see `DEPENDENCY-NOTES.md`. This is a development foundation, with
production hardening and deployment covered by later milestones.
