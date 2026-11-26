# NexaHORECA UAT execution and sign-off

Status: **automated business-chain and browser verification passed; business acceptance not signed**.

This is the release acceptance record for Step 21, dated 24 November 2026. Use [the testing guide](STEP-21-TESTING-AND-UAT.md) for repeatable commands, scope, business scripts and device criteria. Do not substitute automated pass counts for business-user approval.

## Automated evidence

| Check | Result | Evidence |
| --- | --- | --- |
| Existing API regression, isolated PostgreSQL | 278 passed | `artifacts/step21-api-baseline.log` |
| New end-to-end business chains and populated performance test | 4 passed, including final strengthened stock/Finance checks | `artifacts/step21-final-api.log` |
| Shared TS/client/offline utilities | 41 passed | `artifacts/step21-shared.log` |
| Shared React component rendering | 5 passed | `artifacts/step21-components.log` |
| Workspace type checking and lint | Passed with component tests included | `artifacts/step21-typecheck.log`, `artifacts/step21-lint.log` |
| Full browser regression after fixture correction | 81 passed, no skips, one worker, Edge | `artifacts/step21-browser-final.log` |
| Populated local latency regression | Passed; 100 measured reads; endpoint p95 17.58–86.99 ms, max 297.71 ms | `artifacts/step21-performance.json` |
| Next.js production build | Passed, isolated .next-e2e output; live frontend retained | `artifacts/step21-build.log` |
| Android/iOS native bundle exports | Passed for both platforms | `artifacts/step21-mobile-android.log`, `artifacts/step21-mobile-ios.log` |
| India demo opening/current reconciliation | Passed, read-only; inventory/reservations, stock valuation and trial balance agree | `artifacts/step21-demo-validation.json` |

Artifacts are local and ignored by source control. Retain sanitized copies with the reviewed release. Security-bearing browser traces and screenshots require restricted storage.

## Defect and gap register

| ID | Classification | Finding | Status / disposition |
| --- | --- | --- | --- |
| GAP-21-01 | Business scope gap | Shortage/reorder creates procurement requirement; PR creation/submission remains a buyer action. Automatic draft PR creation is an earlier extended-scope request. | Open. Business owner must confirm acceptance of current behavior or request the extended implementation before accepting this scenario. Approval of the PR must remain independent. |
| GATE-21-02 | Native-device acceptance | Bundles/browser viewports do not establish physical-phone GPS, offline persistence, camera, push or OS permission behavior. | Pending Android/iOS execution with device evidence. |
| GATE-21-03 | Deployment acceptance | Local serial latency does not certify production concurrency/capacity or production mail/push/map configuration. | Pending staging load target and environment verification. |
| GATE-21-04 | Human acceptance | No nominated business users have executed and signed this UAT record. | Pending the business execution table below. |
| TEST-21-01 | Test isolation | Full browser regression found reporting inherited a minimum-order policy from preceding pricing tests, blocking its sample order. | Closed. Fixture explicitly establishes minimum-order conditions; complete rerun 81/81 passed. Original evidence `artifacts/step21-browser-all.log` (80 passed / 1 failed); final evidence `artifacts/step21-browser-final.log`. |

Test setup corrections while developing the acceptance suite: Sales detail does not expose WMS reservations (the test now reads canonical WMS reservations), and supplier email must be present for the PO notice consumer (the test fixture now provides it). These were test assumptions, not production defects. Record any actual product defect separately with severity, reproduction, affected document, fix and retest evidence.

Severity policy: critical = data loss/security breach/irreconcilable finance or stock; high = core chain blocked with no safe workaround; medium = supported workaround or isolated incorrect behavior; low = presentation/usability. Critical/high defects prevent acceptance. Any accepted medium/low exception needs an owner and target date.

## Business execution record

Complete one row per execution; link detailed evidence containing document codes, inputs and expected/actual amounts.

| UAT ID | Responsible function | Tester | Date / version / device | Evidence / document codes | Result / defect / retest |
| --- | --- | --- | --- | --- | --- |
| UAT-01 | Sales, customer, WMS, Logistics, Finance | Pending | Pending | Pending | Not executed by business users |
| UAT-02 | CRM / Sales | Pending | Pending | Pending | Not executed by business users |
| UAT-03 | Procurement / WMS / supplier | Pending | Pending | Pending | Not executed; GAP-21-01 to resolve |
| UAT-04 | Procurement / Finance | Pending | Pending | Pending | Not executed by business users |
| UAT-05 credit | Customer Service / WMS / Finance | Pending | Pending | Pending | Not executed by business users |
| UAT-05 replacement | Customer Service / Sales / Logistics | Pending | Pending | Pending | Not executed by business users |
| UAT-05 refund | Customer Service / Finance | Pending | Pending | Pending | Not executed by business users |
| UAT-06 | Security / module owners | Pending | Pending | Pending | Not executed by business users |
| UAT-07 | Executive / reporting / documents | Pending | Pending | Pending | Not executed by business users |
| Android device | Field Sales / driver / customer | Pending | Pending | Pending | Not executed on physical phone |
| iOS device | Field Sales / driver / customer | Pending | Pending | Pending | Not executed on physical phone |

## Sign-off decision

Release/version: Pending. Acceptance environment/company: Pending. Review date: Pending.

| Approver | Name | Decision (accept / reject / conditional) | Date | Evidence and accepted exceptions |
| --- | --- | --- | --- | --- |
| Sales owner | Pending | Pending | Pending | Pending |
| Supply Chain owner | Pending | Pending | Pending | Pending |
| Finance owner | Pending | Pending | Pending | Pending |
| Customer Service owner | Pending | Pending | Pending | Pending |
| Security / technical owner | Pending | Pending | Pending | Pending |
| Business sponsor / final authority | Pending | Pending | Pending | Pending |

Step 21 exit criterion remains pending until required business chains and device acceptance are evidenced, critical/high defects are closed, opening/current data reconciles and these authorized decisions are recorded. No signature or approval is inferred from a test run.
