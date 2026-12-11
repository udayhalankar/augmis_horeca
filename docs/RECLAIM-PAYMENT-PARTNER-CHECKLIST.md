# RECLAIM payment-partner checklist

For conversations with payment aggregators and banks. Status: draft, 8 December 2026.

## What to tell them

> RECLAIM is an online marketplace in India where businesses hire vetted providers for payment follow-up, document errands and site inspections. The customer pays a fixed service fee for each milestone in advance. When the customer approves the work, the provider is paid, less our commission. We do not want to hold customer money ourselves. Debts recovered for a customer are paid directly to that customer and never pass through us or you.

Describe payment follow-up openly. Some partners restrict anything connected with debt collection, and it is better to learn that now than after integration.

## Must have

If the answer to any of these is no, the pilot's payment flow has to change. Get the answers **in writing**.

| # | Question | Why it matters | Answer |
|---|---|---|---|
| 1 | Are you authorised by the RBI as a payment aggregator, or which authorised bank or aggregator do you operate through? | RECLAIM must not hold the money itself | |
| 2 | Do you accept this business type, including business payment follow-up? | A later refusal would stop the service | |
| 3 | Can the provider's share be held until we confirm the work is approved? | This is the core promise to both sides | |
| 4 | What is the longest time you can hold it, and what happens after that? | Milestones can take weeks, and disputes longer | |
| 5 | Can one payment be split between the provider and our commission? | Commission is taken at payout | |
| 6 | Can you refund all or part of a payment while the provider's share is held? | Cancellations and disputes | |
| 7 | Can a held amount stay frozen during a dispute? | Disputed work must not be paid | |
| 8 | Do you verify each provider's identity and bank account, and what do they submit? | It affects provider registration | |
| 9 | Do you send signed payment messages, and can we look up a payment's status ourselves? | RECLAIM never trusts the browser for payment status | |
| 10 | Can we safely repeat a payout request without paying twice? | Network failures happen | |

## Commercial terms

| # | Question | Answer |
|---|---|---|
| 11 | Fees for UPI, cards, net banking, transfers to providers, refunds and chargebacks | |
| 12 | Setup fee, yearly fee, minimum volume, security deposit | |
| 13 | How long after approval does the provider receive the money? | |
| 14 | Who bears the loss on a chargeback after the provider has been paid? | |
| 15 | Limits per payment, per day and per provider | |
| 16 | Notice period, and what happens to held money if the contract ends | |

## Operations and wording

| # | Question | Answer |
|---|---|---|
| 17 | Daily settlement report format, for matching cases, payments and bank settlements | |
| 18 | Test environment covering holds, splits, refunds and payouts | |
| 19 | Support contact and response time for a failed payout | |
| 20 | May we call this "escrow"? If not, what wording do you approve? | |
| 21 | What do you need from us: company documents, website pages, policies, agreements? | |

## Ask your accountant or lawyer

- GST on RECLAIM's commission and on the provider's fee, and who invoices whom.
- Whether RECLAIM must deduct or collect tax when paying providers through the platform.
- The customer and provider agreements, the refund policy and the dispute process.
- Permitted conduct when following up business payments for someone else.

## Comparing partners

Speak to at least two. Shortlist only those that answer **yes in writing to questions 1 to 10**. Then run one full test with each: pay, hold, part-refund, release, and match the settlement report.

| Partner | Questions 1–10 all yes? | Longest hold | Cost per ₹10,000 milestone | Provider paid in | Test passed? |
|---|---|---|---|---|---|
| | | | | | |
| | | | | | |
