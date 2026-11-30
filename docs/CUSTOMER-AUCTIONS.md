# Customer-created reverse auctions (marketplace) — design

Status: **phase 1 built (30 Nov 2026)**; phases 2–3 pending. Decisions confirmed by the product owner on 29 Nov 2026 are marked ✅; defaults chosen by engineering that still need a yes are marked ❓.

## 1. What it is
A signed-in storefront customer creates their own reverse auction for something they need. Qualified suppliers bid down. The customer awards a supplier and **buys directly from that supplier** (marketplace). The platform earns fees and does not appear in the purchase chain.

## 2. Confirmed decisions
| # | Decision |
|---|---|
| ✅ | **Payments through Razorpay**, built and tested in Razorpay **test mode** first. |
| ✅ | **Customer pays ₹500 platform fee** when submitting. Non-refundable. |
| ✅ | **Suppliers pay a 2% deposit before bidding.** Losers are refunded; the winner's deposit is kept. |
| ✅ | **Marketplace:** the winning supplier contracts, delivers and invoices directly to the customer. No PO or sales order in the company's books. |
| ✅ | **Live immediately** after the ₹500 is paid (no staff review). |

## 3. Defaults that need a yes ❓
1. **Deposit basis:** a supplier deposits **2% of the auction's starting price** before bidding, because their bid isn't known yet. On award, the winner is charged **2% of their winning bid** and refunded the difference (the winning bid is always ≤ the start, so the difference is never negative). Losers get everything back.
2. **No award:** if the auction closes with no bids, or the customer doesn't award within **7 days**, **all deposits are refunded**. The customer's ₹500 is kept.
3. **Starting price:** the **customer sets their budget**, and the auction opens at that figure (the highest a supplier may bid). For a catalogue product it is pre-filled from the storefront price. The step and floor reuse the policy rules (3% steps, floor at 50% of the start).
4. **GST:** the ₹500 is **inclusive of 18% GST**, and so is the 2% fee. The platform issues a tax invoice for each fee it keeps.
5. **Privacy:** suppliers see the requirement, the delivery city and the timeline, **not the customer's name**, until award. After award, both parties see each other's contact details.
6. **Who can bid:** approved suppliers whose supplier categories match the chosen product category. This reuses the auto-sourcing category mapping.

## 4. Customer flow (storefront portal)
1. **Create auction** (signed-in customer only).
2. **Choose what you need:** Category → Sub-category → Product type → Sub-type. This uses the existing nested product categories (4 levels).
3. **Pick one:**
   - **A catalogue product** (filtered to the chosen category), or
   - **A custom requirement:** product name; dimensions (L × W × H + unit, or weight/volume); material, colour and finish; free-text specifications; reference images or drawings; quantity and UOM.
4. **Terms:** delivery address (from the customer's addresses), required-by date, budget/starting price, auction window (opens, duration), payment terms offered to the supplier.
5. **Review & pay ₹500** in Razorpay Checkout (card, UPI or netbanking). When payment is confirmed, the auction is published to the auction board and matching suppliers are notified.
6. **My auctions:** status, live bids (lowest bid only, ranked), and **Award** to a supplier (lowest bid suggested) or **close without award**.

## 5. Supplier flow
1. The supplier sees the customer auction on the board or in **My auction invitations**.
2. **Pay the 2% deposit** in Razorpay Checkout → participation is confirmed.
3. The supplier bids on the same market ladder as today.
4. **On close:**
   - Losers are refunded automatically.
   - The winner is charged 2% of the winning bid, and the rest of the deposit is refunded.
   - The winner receives the award plus the customer's contact and delivery details.

## 6. Money flow
| Event | Customer | Supplier |
|---|---|---|
| Submit auction | pays ₹500 (kept) | — |
| Join to bid | — | pays 2% of start (held) |
| Award | — | winner: keeps 2% of winning bid, refund of the rest · losers: full refund |
| No award / cancelled | ₹500 kept | full refund |

Things to know about Razorpay:
- **Test mode is free.** Live transactions cost roughly 2% (plus GST) per payment.
- **Razorpay does not return its fee when you refund.** Every refunded supplier deposit costs the platform about 2% of that deposit. A loser's ₹1,000 deposit costs you about ₹20 to refund.
- Refunds take **5–7 working days** to reach the payer.
- You'll need a Razorpay account. Test keys (key id, key secret, webhook secret) go into the API `.env`. Without keys, the app runs a **built-in payment simulator** so the whole flow can be tested locally.

## 7. Build plan (isolated so it can be switched off or removed)
New backend module `app/marketplace/` with its own tables and an on/off company setting. Existing auctions and auto-sourcing are untouched apart from reusing the bid engine.

| Phase | Delivers |
|---|---|
| **1. Requirement & auction** | Category cascade, catalogue-or-custom requirement (dimensions, specs, attachments), terms, customer "My auctions", publishing to the board. Payments simulated. |
| **2. Fees, deposits & award** | ₹500 fee and 2% deposit gates, award or no-award, automatic refunds, fee tax invoices, supplier and customer notifications. Simulator only. |
| **3. Razorpay** | Orders API + Checkout, payment signature verification, webhooks (captured / failed / refunded), Refunds API, reconciliation screen for finance. Test-mode keys. |

Each phase ships with backend tests and is usable on its own before the next starts.

## 8. Decisions confirmed on 29 Nov 2026 (supersede §3)
- Customer platform fee is **₹2,000** (incl. 18% GST), non-refundable.
- Supplier deposit is **2% of the starting price**. Losers are refunded. The winner's deposit is **held as security**; staff release or keep it.
- Refunds are paid **less the payment-gateway charge** (setting, default 2.36% incl. GST). Suppliers are told before paying.
- The customer may change the bid step (0.5–20%) and floor (10–95%) within limits.

## 9. Phase 1 — what exists
- **Engine:** a separate module `app/marketplace/` with its own tables (`marketplace_requests`, `marketplace_payments`, `marketplace_files`) in migration `20261130_marketplace`. It does **not** use the procurement auction engine. That engine requires catalogue items, and its award creates a PO in the company's books.
- **Settings:** in the auto-sourcing policy, under "Customer-created auctions". The feature runs only when the policy is approved and the switch is on. Suppliers are matched through the same category mapping, which now walks any depth of category tree.
- **Storefront:** "My auctions" has a 4-step wizard (category cascade → catalogue or custom specification with drawings → delivery and terms with a live price ladder → review and pay). Payment uses the **built-in simulator**.
- **Publication:** on payment the auction is published to the public auction board with a "Customer request" badge. Matching suppliers are notified in their portal.
- **Staff list:** `GET /api/v1/marketplace/requests`.

**Not yet:** supplier deposits, bidding, award, refunds (phase 2) and Razorpay (phase 3). Until phase 2, a published customer auction is visible but cannot be bid on.
