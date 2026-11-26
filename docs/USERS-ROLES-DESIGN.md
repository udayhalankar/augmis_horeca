# Users & Roles — frontend design

Open `/admin/users` or `/admin/roles`. The directory presentation follows the supplied Organisation reference: four summary cards, blue information strip, company/role rows, compact directory table, badges and right-aligned create actions. Existing shared schema forms still open in the existing record modal.

The **Directory view / Table view** switch changes presentation only. It does not change saved data or permissions. Navigation displays only the sections already allowed by the administration catalogue. System roles remain read only; existing company-role editing and user assignment rules are retained.

The available model has company users and roles, so the interface does not invent departments, positions, employee IDs or permission inheritance. User status and represented-role counts explicitly describe the displayed page; the server's total is labelled as matching users when a search is applied. Role counts use the already returned available-role list.

## Component ownership

- `apps/web/src/components/ui/directory.tsx` and `directory.css`: reusable, opt-in directory frame, summary cards, expandable rows and badges. All selectors use the `ui-directory-` namespace.
- `apps/web/src/components/masters/access-directory.tsx` and `access-directory.css`: Users & Roles presentation, using the shared directory primitives, buttons and data tables. Module selectors use `access-directory-`.
- `admin-workspace.tsx`: retains existing catalogue/list calls, search/pagination state, form schema, payload handling, save handlers and authorization flags. Only the Users/Roles rendering branches delegate to the new presentation.

The original Users/Roles directory redesign changed presentation only. The subsequent [Organisation & Positions extension](ORGANISATION-POSITIONS.md) adds a separate organisation tab, navigation entry, backend services and tables for dated assignments. Existing security roles, login and transaction workflows remain independent. Plain namespaced CSS follows the repository's existing component style approach; the visual variant is applied only when the directory frame is rendered.

## Verification

- Web TypeScript, lint and production build: `artifacts/users-roles-design-typecheck-final.log`, `users-roles-design-lint-final2.log`, `users-roles-design-build.log`.
- Directory browser check: search, matching rows, pagination state, layout switching, editing modal, narrow viewport, read-only system-role modal and unchanged numbering screen. Evidence: `users-roles-design-browser-final.log` and directory/role screenshots.
- Existing administration workflow: company role creation, permission selection, user creation, assigned role and audit entry. Evidence: `users-roles-design-create-browser.log`.
- Final production-build run: both directory and existing creation/audit browser scenarios passed together — `users-roles-design-production-browser.log` (2 passed).
- Existing demo on port 4000: Users/Roles screens, loaded card styles and mobile width passed without changing business records — `users-roles-design-live.log`; screenshots `users-roles-design-main-users.png`, `users-roles-design-main-roles.png`, `users-roles-design-main-mobile.png`.

Browser mutations use the isolated test database. The application's main company records are not changed by the design work.
