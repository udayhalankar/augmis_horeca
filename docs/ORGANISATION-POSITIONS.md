# Organisation units, positions and user assignments

Open **Users & Roles → Organisation**, the **Organisation** sidebar item, or `http://127.0.0.1:4000/admin/organisation`.

## Build the structure

1. Click **+ Org Unit**. Enter a unit name and type. You may start with a Company unit named NexaHORECA, then add Division, Department, Team, Branch or Warehouse units underneath it. A Company-type unit is an organisational node in the current company, not a new tenant/legal company. Reference codes are generated when blank.
2. On a unit row, choose **+ Sub-Unit** to add a child or **+ Position** to create a position. Give the position its actual job title and choose Head, Manager, Executive, Reviewer, Administrator or Staff. Icons and colour badges identify the type; they do not grant permissions.
3. On a position row, click **+ Assign**. Search for an existing company user in the shared single-input selector, select a result, enter the start date and optional end date, and save. No duplicate user/person master is created.
4. Expand a position to view assignment history. Current, Scheduled, Past and Cancelled statuses are calculated using the company's configured date/timezone. A user whose account was later deactivated remains identifiable in the retained history.
5. Use the pencil button to edit. To change an occupant, end the existing assignment before the new person's start date, then create a new assignment. End dates are **inclusive**: an assignment ending 31 December permits a replacement starting 1 January, not another occupant on 31 December. One person may hold more than one position; one position has only one occupant at a time.

Unit filters select a unit and its subtree. Summary cards are company-wide and cover active units/positions and current assignments; they do not change with the unit filter. Unit filled counts roll up active positions in that unit and its descendants. Assigned-user counts are distinct people, so one person holding two positions is counted once.

## Controls and retained history

- One active Head position per unit, including when that position is vacant.
- Parent/descendant cycles and hierarchies deeper than 32 units are rejected.
- Position reference codes are stable. A position with assignment history cannot be moved to another unit; create a new position instead.
- Overlapping non-cancelled assignment intervals are rejected, including future bookings and open-ended intervals. Concurrent API commands are serialized per company; a database guard also rejects overlapping SQL writes.
- Duplicate exact submissions recover the original result; reusing the identity with changed data is rejected. Edit versions detect stale changes.
- The pause/deactivate icon opens the existing edit modal with Active cleared. Deactivation retains records. Active dependent units/positions must be deactivated first; a position cannot be deactivated while it has current/future assignments.
- Incorrect assignments may be cancelled with a meaningful reason. Cancelled assignments remain in history and cannot be reinstated; no hard-delete endpoint or trash action is provided. Database retention triggers also prevent deletion.
- Changes use the existing audit system, including before/after values and actor context. Cancellation preserves dates, identity and reason rather than deleting the assignment.

## Access and business boundaries

`platform.users.view` allows viewing the directory and searching company users; `platform.users.manage` allows modifying units, positions and assignments. These checks are enforced by FastAPI. Every reference is checked against the current company. New non-cancelled assignments require active positions/users; internal service identities cannot be assigned. The existing shared User Master is reused.

Positions are organisational responsibilities, **not security roles**. Creating a Head, Manager or Administrator position, assigning an owner, or adding a sub-unit does not grant, revoke or inherit any role/permission. Existing login, user/role editing, approval matrices and transaction authorizations remain unchanged. No position-based approval routing, project master, payroll, HR employment record or automatic reporting-manager permission inheritance is introduced.

Assignment and organisation changes have their own idempotency receipts and do not invoke finance or sales transaction synchronization. Schema additions are `organisation_units`, `organisation_positions`, `organisation_assignments` and `organisation_commands`; Alembic revision `20261126_organisation`. Existing users are not automatically assigned to invented units or jobs.

## Verification

Evidence is under `artifacts/organisation-*`:

- `api-regression.log`: **47 passed**, covering organisation/master administration, foundation and security. Includes exact retries, duplicate/different-command concurrent assignments, a direct SQL overlap race, date boundaries, head uniqueness, cycles, stale edits, inactive references, tenant isolation, retained audit/history and unchanged security roles.
- `browser.log`: hierarchy creation, Head position, searchable user assignment, cancellation/history, duplicate Head rejection, desktop/mobile layout, unchanged roles, plus existing Users & Roles UI regression.
- `production-browser.log`: **3 passed** together against the production web build: organisation lifecycle, Users & Roles presentation and existing role/user creation with audit history.
- `typecheck-final.log`, `lint-final2.log`, `build-final.log`: frontend/contracts validation.
- `before-backup.log`, `main-migration.log`, `restore.log`: encrypted pre-migration backup, main migration and post-migration isolated restore rehearsal.
- Restore rehearsal passed at schema `20261126_organisation`: **2 companies and 308 attachment checksums** verified. The local backend was restarted on 9001 and health passed.
- `live.log`: existing India demo on port 4000 passed API, navigation, shared modal, loaded styles and narrow layout checks without creating organisation or assignment records. Isolated test servers were stopped after verification; application ports remain 4000/9001.

Browser writes use the separate test database. No company structure or user assignment is fabricated in the main company by installing the feature. Physical-device acceptance remains separate from narrow browser-viewport checks.
