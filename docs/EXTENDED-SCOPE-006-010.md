# ES-006–010 — Operations, progress, storage and locations

Implemented 27 November 2026. Technical verification is recorded below; business acceptance remains for Uday on laptop and physical Android. Deployment and go-live remain on hold.

## Open the workspace

Open **Operations & progress** in the Enterprise / Control Tower navigation, or visit `http://127.0.0.1:4000/operations`. Backend remains on port 9001. Sign in with the relevant company identity; the demo and real companies remain isolated.

- **Sales Order progress / Purchase Order progress:** search by reference, apply permitted filters and open a record. Details show source lineage, quantities in canonical base UOM, separate operational/delivery/payment states, owners, approvals, blockers, next action and recorded timeline. Warehouse source links open the existing operation/order. Document reference codes retain their original underscores.
- **Leadership dashboards:** Enterprise, Sales, Supply Chain, Procurement, Warehouse, Logistics and Finance appear according to leadership grants and source-module permissions. Click a metric for contributing records and, with export permission, download the same filtered evidence as CSV. Personal views retain assigned/self scope. Unsupported attribution is explicitly omitted with a message, rather than silently displaying company totals.
- **Incoming / outgoing:** choose a business day and warehouse. Expected PO/ASN receipts, transfers and order dispatch workload are distinct from actual physical boundary movements. Internal QC and putaway do not inflate physical receipts. Overdue, upcoming, unscheduled and rescheduled work remains identifiable.
- **Storage layout:** choose warehouse, view the 2D schematic or accessible table, filter by status and click a bin. The detail includes hierarchy, SKU/variant quantities, buckets, movement ledger, tasks and inbound capacity reservations. Permitted putaway, transfer, count and adjustment links open existing shared warehouse forms with the bin preselected.

The browser supports the detailed filter and CSV workflows. Native Operations provides authorized dashboard evidence, order progress, warehouse/day selection, paginated order search and accessible storage details. Native storage uses cards/list rather than a 2D drawing; full browser filter/export and location-context action parity is not claimed.

## Permissions and calculation rules

`operations.view` grants the internal workspace; `operations.export` controls evidence export. Leadership grants are `operations.sales.leadership`, `operations.supply_chain.leadership`, `operations.procurement.leadership`, `operations.warehouse.leadership`, `operations.logistics.leadership` and `operations.finance.leadership`. Enterprise also requires `owner.view`. Source-module authorization still applies to figures and drill-through. External supplier/customer identities cannot use internal leadership dashboards. The new Supply Chain head role has read visibility across operations, without Finance bank or approval permissions. Role seeding preserves custom roles and existing passwords.

Reporting facts and established executive formulas supply dashboard values. Quantities and currencies are partitioned rather than added across incompatible units. Blank dates allow all-history source reports; additional executive valuation/ratio KPIs explicitly identify their current-month period. Entity filters that cannot be attributed suppress those additional KPIs. A selected period beyond their supported valuation window leaves full-history source facts available with an explanation.

Receipt/payment allocation is invoice-level. The progress view does not invent per-SKU paid quantities. Existing authoritative cancellation, holds, reopening and closure remain enforced by their modules. Timeline events use recorded source/audit timestamps. Where exact stage-entry time is missing, elapsed time is unknown rather than inferred from a later edit. Operations settings configure stage SLA hours and the stale-data threshold; changes require permission, version and reason. Data has an as-of timestamp and browser refreshes on focus/reconnection and periodically when no editor/detail is open. Failed refresh/offline data is marked stale.

## Warehouse setup

1. In **Product Master → Storage profile**, capture the appropriate measure **per canonical base unit**: weight kg, volume cubic metres, carton positions or pallet positions. Include segregation classification where required.
2. In **Bin Master → Storage configuration**, choose capacity basis and capacity, mixed-SKU/segregation rules, blocking and an optional same-warehouse overflow bin. Overflow is a suggested authorized destination; the server does not move stock automatically.
3. Enable layout placement explicitly and set grid coordinates/width/height. Configured overlapping rectangles are rejected. Unconfigured locations use a labelled automatic schematic, not a surveyed physical plan.
4. In **Warehouse Master → Operating window**, set IANA timezone, shift start/end and business-day cutoff. Company timezone/default all-day window applies where absent.
5. Open a usable, measured bin and choose **Reserve incoming capacity**. Select the actual open PO or inbound warehouse transfer, product, base quantity, expiry and reason. Unreceived source coverage limits reservations. Receipt/transfer consumes matching reservation capacity; release uses an auditable versioned command.

Physical non-transit buckets and remaining inbound commitments consume capacity. Missing product measures/capacity remain **Capacity unknown**. Blocked, inactive, returns, hold and damage areas do not appear available for normal putaway. Existing reservations and concurrent stock/capacity commands are serialized; positive stock movements enforce configured capacity and compatibility. No stock totals can be directly edited in the layout. Lots/batches/expiry are shown only where source support exists; this batch does not create a lot-tracking subsystem.

## Shared OSM location picker

Normal customer billing/delivery addresses, prospects, supplier/warehouse addresses and applicable CRM/delivery planning forms use shared location metadata and components in browser and native. Raw coordinate fields are hidden when the map field is present. Imports/legacy authorized API support remain compatible.

1. Open **Select on map**. Enter a public business address and press **Search address**; typing alone never calls the provider.
2. Choose a result, or pan/zoom and place/drag a pin. Review the address and enter the location reason. Current device position is an explicit optional action.
3. Press **Confirm location**, then save the surrounding business form. Confirmation stores immutable company-scoped coordinates/address/structured address parts, source, accuracy where supplied, actor and server timestamp. Required pins are validated; no missing coordinate defaults to 0,0.
4. If unavailable, select the manual-address fallback, enter address/reason and confirm. The saved selection is explicitly unverified and has no coordinates.

CRM **My field day** keeps a visit planning pin separate from the saved reference/master location. Only authorized managers change reference coordinates. Start Day, End Day and GPS check-in explicitly request device evidence; physical verification still checks age, accuracy and distance against the saved reference. A planning pin cannot satisfy that check. If browser location is blocked, enable this site's location permission and retry, or enter a reason under **GPS unavailable / declined** and use the applicable manual action. Manual attendance/visits remain unverified and create review tasks; delivery evidence exceptions do not complete a POD or trigger invoicing. No background tracking is added.

The duplicate React keys affecting field-day controls with no selected account were fixed during live acceptance. The GPS-denial message now explains browser permission recovery and the unverified-review alternative.

### Provider configuration and restrictions

No Google Maps API key is required. Leaflet 1.9.4 renders the shared map, including the Expo WebView renderer. Configuration is server-controlled:

```dotenv
MAPS_TILE_URL=https://tile.openstreetmap.org/{z}/{x}/{y}.png
MAPS_GEOCODER_URL=https://nominatim.openstreetmap.org/search
MAPS_USER_AGENT=NexaHORECA/1.0 (interactive business address selection)
MAPS_SEARCH_ENABLED=true
```

Public OSM hosting is capacity-limited and best-effort. The [Nominatim policy](https://operations.osmfoundation.org/policies/nominatim/) permits moderate interactive use, requires application-wide maximum one request/second, identifying requests and cached repeated results, and prohibits autocomplete/systematic POI harvesting. This implementation uses explicit search, a global database-serialized rate gate across workers/companies and a seven-day search cache; provider endpoints are replaceable. Search only public business addresses; do not send confidential/personal details. Search throttling/provider errors are visible and manual entry remains available.

The [tile policy](https://operations.osmfoundation.org/policies/tiles/) requires visible attribution, valid web Referer/native identification and normal cache handling. The renderer retains attribution and caching and provides no offline tile download/prefetch. Higher volume or production availability guarantees require an appropriate hosted/self-hosted provider. Automated checks mock tiles/geocoder rather than consuming the public service. Public-provider uptime, complete address coverage and physical Android runtime are not certified by those tests. Traffic-aware routing, automated visit optimization and surrounding-prospect discovery remain separate scope.

## Database, recovery and evidence

Main database migrated to `20261127_location_address`, through operations/maps and visit-evidence revisions. Tables add operations policy, capacity commitments and immutable location selections/search cache/rate gate; masters remain canonical. Real-company sample stock/measurements/locations were not fabricated.

Encrypted before/after backups and isolated restore checks passed. The final restore verified two companies and 312 attachment checksums. Private archives stay in ignored `var/backups`; credentials are not documented here.

| Check | Evidence / result |
| --- | --- |
| Backend regression across relevant modules | `artifacts/es06-10-backend.log`: 81 passed |
| Operations/reporting checks | `artifacts/es06-10-final-backend.log`: 32 passed |
| Latest operations acceptance, including final storage links | `artifacts/es06-10-acceptance-backend.log`: 18 passed; pytest cache-write warning only |
| Browser acceptance | `artifacts/es06-10-acceptance-browser.log`: 4 passed — real partial PO progress/CSV/daily, denied-GPS unverified attendance, mobile-width shared capacity form/bin-context action, OSM confirmation/manual fallback |
| Live demo read-only API checks | `artifacts/es06-10-main-smoke.json`: 13 endpoints |
| Live browser on port 4000 | `artifacts/es06-10-live-browser.json`: operations/storage and CRM field day; no page/console errors after key correction |
| Typecheck / lint / production web build | `artifacts/es06-10-final-typecheck.log`, `es06-10-final-lint.log`, `es06-10-final-build.log` |
| Android bundle export | `artifacts/es06-10-android-export.log`; export is not an installed-device test |
| Backup restoration | `artifacts/es06-10-post-migration-restore.log` |

Dependency audit is recorded in `artifacts/es06-10-dependency-audit.json`: 13 advisories (2 high, 10 moderate, 1 low) in the existing Expo toolchain/dependency chain. Existing Expo, CLI and Zod versions match the pre-change lockfile; new Leaflet/WebView packages are not listed as advisory nodes. No forced Expo downgrade or unrelated dependency change was applied. This remains dependency-maintenance work before production, not a claim of a clean security audit.

## Uday's acceptance checklist — pending

- Laptop: inspect a partial SO/PO, follow its sources and compare operational, delivered/received, invoiced and allocated balances to the source modules.
- Sign in as leadership, field executive and external supplier: verify permitted dashboards/evidence/exports and assigned scope.
- Configure one measured bin/product and confirm vacancy, inbound commitment, partial receipt consumption and overflow/blocked-location rejection.
- Verify today's expected versus physical incoming/outgoing in the warehouse timezone, including overdue and transfer cases.
- Laptop and physical Android: confirm a business address/pin, retain a separate visit planning pin, deny GPS, submit an unverified exception and review its task. Then test an explicitly permitted valid GPS check-in.
- On Android, confirm WebView rendering, location permission prompts, reconnect behaviour and keyboard/modal usability using a compatible installed Expo development build.

Business sign-off is pending until these checks are executed. Existing broader production/performance and later-scope requirements remain separate.
