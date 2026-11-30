# Auto-sourcing reverse auction — design (draft for review)

Status: **first increment built** (see §11). Additive module; nothing runs until a company policy is approved and enabled.

## 1. Goal

When a storefront order contains items that are not in stock, source the shortfall automatically through a public reverse-auction board where only qualified suppliers can bid, without manual PR or auction approval, and without changing the in-stock path.

## 2. End-to-end flow

```
Storefront order confirmed (existing)
  ├─ line in stock ──────────────► reserve & fulfil from store/warehouse (existing, unchanged)
  └─ line short (unmet qty) ─────► waiting order, customer notified (existing)
        │
        ▼  NEW: auto-sourcing listener (business event: unmet demand)
  1. Check auto-sourcing policy for the product's category      (guardrails, §4)
  2. Create purchase requirement → PR, status "approved by policy" (no manual approval)
  3. Group short lines into the next auction slot, one auction per category per warehouse
  4. Create auction from the PR, status "approved by policy", opens in 10 minutes
  5. Invite qualified suppliers of that category (local suppliers first, §6)
  6. Notify: in-app + email + WhatsApp/SMS (§8); listing appears on the public board
        │
        ▼  existing auction engine
  7. Live bidding (existing rules: decrements, extensions, minimum suppliers)
  8. Close → evaluation → award → PO → ASN → GRN → FIFO allocation to the waiting order (existing)
        │
        └─ no valid bids ──► reschedule to next slot (max N times) → then escalate to buyer (§7)
```

Only step 2 and step 4 touch existing rules: they record the **policy** as the approver instead of a person (one hook in the PR and auction approval checks). Everything else calls existing services.

## 3. Public reverse-auction board (new page, like the storefront)

- Public URL, for example `/auctions/board`. Anyone can **view**; only signed-in, qualified suppliers can **participate**.
- Each listing shows: auction code, category, items with quantity and UOM, specifications, delivery **city or area only** (no customer name, no street address), required-by date, starting price, the current lowest bid once live, a countdown, and status (Upcoming / Live / Closed / Rescheduled).
- Filters: category, delivery area, status, starts within.
- "Participate" goes to the supplier portal login; unqualified suppliers see why they cannot bid and how to qualify (onboarding).
- Never shown: customer name, order reference, PR/SO numbers, other suppliers' identities.

## 4. Auto-sourcing policy (approved once by a manager)

This record replaces per-auction approval. It is created and approved through the existing approval engine, so the control moves from each auction to the policy.

| Setting | Example | Purpose |
|---|---|---|
| Categories / products in scope | Cups, Food boxes | Only these auto-source |
| Customer eligibility | Active, credit-approved storefront customers; order not under commercial review | Stops spam or test orders triggering procurement |
| Max value per auction | ₹2,00,000 | Spend guardrail |
| Max daily auto-sourced value | ₹10,00,000 | Spend guardrail |
| Start delay | 10 minutes | "Auction begins in 10 minutes" |
| Slot schedule | Every hour, 09:00–19:00 | Batching and rescheduling |
| Duration and extension | 20 min, +2 min if bid in the last 2 min | Uses the existing live engine |
| Starting price rule | See §5 | |
| Minimum decrement | See §5 | |
| Minimum qualified suppliers | 2 (existing engine minimum) | Fair competition |
| Local preference | See §6 | |
| Max reschedules | 3 | Then escalate |
| Award mode | Auto-award lowest compliant bid ≤ ceiling, or buyer confirms | PO commits money; see open question Q1 |

## 5. Pricing model (agreed)

**Starting price per item = 70% of the price the customer actually pays (agreed).**
The customer's price **after** any agreed discount or special rate, excluding GST, taken from the confirmed order line.
Examples: standard customer ₹100 → starts at ₹70; customer with a 15% discount pays ₹85 → starts at ₹59.50; customer with a special rate of ₹65 → starts at ₹45.50. Every order keeps at least a 30% gross margin.
When one auction combines several orders for the same item at different prices, the **lowest** of those prices sets the starting price, so no order in the batch falls below 30%.

**Bid step = 3% of the starting price, a fixed amount per item (not compounding).**
Example: starting price ₹200 → step ₹6 → bids 194, 188, 182, …
The existing engine supports this as `reduction_type = amount` with `minimum_reduction = 3% × starting price`, set per item when the auction is created. (The engine's percentage mode measures from the previous bid and would compound, 200 → 194 → 188.18, so it is not used.)

**Bids form a market ladder (agreed):** every new bid must be at least one step below the **current lowest bid of any supplier**. If supplier X bids ₹194, supplier Y must bid ₹188 or less, then X must go to ₹182 or less. This is one opt-in rule in bid validation, used only by auto-sourced auctions; existing auctions keep their current "improve on your own bid" rule.

**Floor price (agreed):** bids below **50% of the starting price** are rejected (₹70 start → no bids below ₹35). The percentage is a policy setting.

**Margin basis (agreed):** the starting price is based on the discounted order price, not the standard storefront price, so the 30% margin holds for every customer:

| | Regular customer | 15% discount | Special rate |
|---|---|---|---|
| Customer pays | ₹100 | ₹85 | ₹65 |
| Auction starts at (70%) | ₹70 | ₹59.50 | ₹45.50 |
| Bid step (3% of start) | ₹2.10 | ₹1.79 | ₹1.37 |
| Floor (50% of start) | ₹35 | ₹29.75 | ₹22.75 |
| Minimum margin if it closes at the start | ₹30 | ₹25.50 | ₹19.50 |

**Multi-item auctions** (one auction per category): the starting price and step apply **per item**; suppliers bid on every item, and the winner is decided on the basket total (or per item if split awards are allowed, see Q3).

## 6. Preference for suppliers near the order

Correction: what matters is where goods are **delivered**, which is the receiving **warehouse**, not the customer's address. Suppliers deliver to the warehouse that fulfils the order. Use the warehouse's city or region (or the customer's area only if you plan direct-to-customer supplier delivery).

Options (pick one):
1. **Early invitation (recommended, simple and fair):** local suppliers are invited at T−10 min; other qualified suppliers at T−5 min. Everyone bids on equal terms.
2. **Tie-break:** at equal bid amounts, the local supplier ranks first.
3. **Price preference:** a local supplier's bid is evaluated as X% lower (e.g. 2%). This is stronger but must be published in the auction terms, and it can deter non-local suppliers.

"Local" = supplier's registered address within the same city or state as the receiving warehouse (or within N km once supplier locations are geocoded).

## 7. No bids → reschedule

- At close with no compliant bids (or below the minimum supplier count): reschedule to the **next slot**, keep the same listing, and re-notify suppliers.
- After **3** reschedules: stop and notify the buyer. They can raise the ceiling, invite more suppliers or switch to a standard RFQ.
- The customer's waiting order shows "Sourcing in progress" (existing waiting-order notices); no delivery date is promised until award.

## 8. Notifications: free and low-cost options

| Channel | Cost | Notes |
|---|---|---|
| In-app (existing) | Free | Supplier portal notifications |
| Email (existing outbox, Resend) | Free tier ≈ 3,000/month | Already integrated |
| Browser web push | Free | Works for suppliers who allow notifications; no provider needed |
| Telegram bot | Free | Fully free API; suppliers must start the bot once |
| WhatsApp Cloud API (direct from Meta, no reseller) | Low per-message charge for business-initiated "utility" templates; some service messages free | Needs a Meta Business account, a verified number and **pre-approved templates**. The cheapest WhatsApp route. |
| SMS (India) | Paid (low per SMS) | **DLT registration is mandatory** in India for business SMS; no genuinely free production option |

Recommendation: start with in-app + email + web push (all free), add the **WhatsApp Cloud API** directly from Meta for invitations ("Auction AUC-123 for Cups starts at 14:10; quantity 5,000 EA; deliver to Bengaluru"), and treat SMS as optional. Verify current Meta and DLT pricing before go-live; it changes.

## 9. What changes in existing code

| Area | Change | Risk |
|---|---|---|
| PR approval check | Accept "approved by auto-sourcing policy" as the approver for PRs created by the listener | Low; one guarded branch, covered by tests |
| Auction publish check | Same, for auction configuration approval | Low; same pattern |
| Everything else | No change; new module calls existing services | — |

New: an auto-sourcing module (policy, listener, slot scheduler, local-preference invitations), the public board API and page, a notification channel adapter (web push / WhatsApp), and tables for policy, slot, listing and channel subscriptions. Off by default; existing behaviour is identical while the switch is off.

## 10. Open questions

1. **Award:** auto-award the lowest compliant bid within the ceiling, or require a buyer to confirm the award (one click)? Recommended: buyer confirms (one click), because the award commits money through the PO.
2. **Batching window:** split each order immediately, or batch all short lines per category every slot (fewer, larger auctions; better prices)? Recommended: batch per slot.
3. **Partial supply:** can several suppliers win parts of a category auction (split award), or one winner per auction?
4. **Supplier delivery:** always to the warehouse, or sometimes directly to the customer?
5. **Public board:** show the current lowest bid publicly, or only to participants?

## 11. Implementation status (first increment)

Decisions applied: buyer confirms the award (existing award flow); shortfalls are batched per category and receiving warehouse at each run; one winner per auction; suppliers deliver to the warehouse; the public board shows the current lowest bid.

**Built**
- Module `services/api/app/auto_sourcing/` (policy, batches, sourced lines) and migration `20261128_auto_sourcing` (three new tables only).
- Background worker every 30 s (`AUTO_SOURCING_SCHEDULER_ENABLED`, default on; it does nothing without an approved, enabled policy). "Run now" is available in the UI.
- Flow: confirmed storefront order with unavailable quantity → requirement per product → requisition created by the policy buyer and approved by the policy approver through the existing review → auction saved, submitted, approved and published through the existing auction service → local suppliers invited and qualified first, others after the head start → bidding opens 10 minutes later.
- Pricing: start = 70% of the customer's discounted price (lowest across the batch), step = 3% of the item start, floor = 50%; the market ladder is enforced in bid validation only for auctions marked as auto-sourced.
- No valid bids → existing controlled revision → next slot (60 min) → after 3 reschedules the buyer is notified (escalated). Limits per auction and per day also escalate.
- Policy approval requires a manager independent of the author and the named buyer, with auction and purchasing approval authority. Any edit returns the policy to draft.
- Public board: `/auction-board/<store-slug>` (API `GET /api/v1/public/auction-board/<slug>`). Shows items, quantities, delivery city/state, timings, starting price, current lowest, next allowed bid and floor. No customer, order, requisition or supplier identities.
- Internal screen: Reverse auctions → **Auto-sourcing** tab (policy, approval, suspend, run now, batch history).
- Notifications: existing in-app and email notifications (invitations, qualification, escalations, bids received).
- Tests: `services/api/tests/test_auto_sourcing.py` (pricing, ladder and floor, existing auctions unchanged, independent approval, full storefront-to-auction flow, local head start, idempotency, reschedule then escalation, no-policy no-op).

**Changes to existing code**
- `auctions/live.py`: an opt-in ladder/floor check, active only when the auction configuration carries the auto-sourcing marker.
- `main.py`, `core/config.py`, `alembic/env.py`, `tests/conftest.py`: wiring for the new module and worker.
- Web: new tab in the auctions workspace, new public board page.

**To enable locally**
1. `cd services/api && .venv/Scripts/python.exe -m alembic upgrade head`, then restart the API.
2. Reverse auctions → Auto-sourcing: choose the buyer, payment terms and category mapping, tick "Enable", save.
3. A different manager approves the policy.

**Not yet built**
- WhatsApp / SMS / web push delivery (needs a provider account; WhatsApp needs pre-approved templates).
- Time-of-day slot calendar (reschedules currently use a fixed delay).
- Showing the current lowest bid inside the supplier bidding room (suppliers see it on the public board; the room shows rank).
