# Moneda commission system redesign proposal

Date: 2026-12-01. **Recommendation only; not implemented.** Grounded in the [current-state investigation](moneda-commission-system-current-state.md) and [current flowcharts](moneda-commission-system-flowcharts.md).

## Decisions required before a slab redesign

The current code has flat per-line/recipient percentages and no numeric slabs. A progressive or value-band redesign would introduce business rules, not merely correct existing arithmetic. Obtain explicit decisions on:

1. Metric: discounted net revenue, collected revenue, quantity, margin, or another measure; master currency, tax/freight/credit treatment.
2. Scope: individual line, order, invoice, customer, recipient, or period aggregation.
3. Method: one flat rate on the whole qualifying base or progressive rate per band.
4. Bounds: inclusive lower/exclusive upper intervals, first-band gap, open-ended maximum, negative values and overlap rejection.
5. Entitlements: converter versus assigned salesperson, one manager or hierarchy, additive rates versus shared budget, combined cap, inactive/changed-role eligibility.
6. Recognition: finalization, full bank receipt, proportional receipt, or another event; due clock origin and calendar.
7. Authorization: Superadmin-only versus explicit delegated configuration permission; self-approval and independent approval expectations.
8. Refunds, receipt voids, over-credit, clawbacks, already-paid commissions, customer bearer privacy and separate settlement.
9. Existing orders: preserve existing entitlements, correct only named demonstrably defective records through reviewed adjustments, or adopt a new policy from a specified date.

Do not infer these decisions from seed constants or UI labels. Existing seed maxima are historical migration identifiers, not authority for today's intended policy.

## What should remain

- Server-side commercial pricing, discounted immutable final OC lines and source version references.
- Persisted optional individual/customer/product/category/customer-type configuration and explicit disabled/inherit states.
- Separate creator and manager allocation identities; customer bearer liabilities segregated from employee liabilities.
- Actor/customer scope controls, Superadmin bank verification and retained soft-cancellation history.
- Decimal HALF_UP cent accounting intent, natural-key uniqueness, recorded source context and configuration provenance.
- Working Order editability with immutable finalized commercial snapshots.
- GPS, device approval, authentication and session policy remain outside this redesign.

Existing records should remain readable. Preserve raw historic snapshots even when they contain defects; never silently reinterpret them under today's rules.

## Central calculation boundary

Introduce a pure calculation service that accepts:

- Validated finalized commercial line snapshots in canonical master currency.
- An explicit effective policy version and business effective timestamp.
- Frozen recipient identity/role/manager eligibility context.
- Relevant verified receipt/refund events when policy depends on collection.
- A fully resolved set of rate/band/base rules.

Return an immutable calculation result: basis per line, rule and version, matching band(s), exact unrounded amounts, rounded recipient amounts, rounding allocations, customer versus internal liabilities and reconciliation totals. It must not send mail, query mutable current user policy during arithmetic, or write payouts.

Rule selection should produce a deterministic trace before calculation. Reject equally specific overlapping rules instead of depending on timestamp/list order; use explicit version identities. Apply the same effective timestamp to individual, default and maximum lookups. Validate ceilings consistently across all supported configuration sources; plan an explicit legacy compatibility migration instead of silently raising maximums.

Persist the actual base formula result, not only an OC_NET_AMOUNT label. Master EUR versus display-currency amounts must be explicit. Transport, taxes, discount and refund attribution must be prescribed by the approved policy.

If slabs are approved, use typed bands and reject invalid/gapped/overlapping ranges according to the chosen policy at publication. Progressive evaluation should persist a breakdown per band; flat-band evaluation should persist the single selected band and whole applied base. Tests must distinguish these methods so one cannot silently replace the other.

## Financial data design

Suggested new versioned structures; final collection names can follow project conventions:

| Structure | Purpose and immutable facts |
| --- | --- |
| commission_policy_versions | Published configuration version, effective interval, scope, band method, bases, recipients, caps, approval and publisher |
| commission_calculations | Source OC/version, policy version, effective timestamp, input hash, engine version, recipient context, calculation trace and exact/rounded outputs |
| commission_entitlements | Separate recipient/currency liability linked to calculation; append-only earned and reversal postings |
| commission_events | Durable finalization, receipt verification/void, refund, approval and correction event identities |
| commission_settlements | Settlement batch, recipient/currency, verified destination reference, total and workflow status |
| commission_settlement_items | Explicit entitlement allocations and reserved/paid amounts; unique provider or internal idempotency references |
| commission_adjustments | Reasoned signed correction/reversal postings referencing original calculation and originating refund/credit event |
| outbox | Transactionally queued notification/accounting work with retry identity |
| audit_logs | Actor/service identity, action, source/version, approvals, correlation ID and safe before/after metadata |

Do not use parent paid_amount as the sole record of settlement. It cannot tell which employee was paid, which entitlement was consumed, or whether a retry duplicates payment. Derive balances from postings and settlement allocations; maintain materialized totals only as rebuildable projections.

Keep customer incentives on a distinct recipient/liability namespace and privacy authorization path. Do not blend customer amounts into an employee parent and later try to infer settlement from presentation lines.

## Atomic lifecycle and event ordering

In one Mongo transaction, finalization should validate the immutable commercial source, reserve the natural key, insert OC/calculation/entitlements and durable event/outbox rows. Use unique source-version/policy-version/calculation-kind identity. Avoid compensating deletion of only the OC while children remain.

A durable, idempotent reconciliation command should consume both OC finalization and receipt changes. It must produce the same eligibility regardless of event ordering:

- Receipt before finalization: later finalization observes already verified receipt state.
- Finalization before receipt: later confirmation releases eligible entitlements.
- Receipt void/refund: eligibility/reversal is reconciled under the approved policy.
- Duplicate event: no second entitlement or payout.
- Terminal cancellation: never reactivated by generic receipt handling.

Publish approved state transitions centrally and reject unsupported transitions from every API and direct service caller. Do not equate bank receipt verification with commission approval. If separate commission approval is required, model it explicitly and snapshot the approver/version.

The current 30-day clock and full-versus-partial collection behavior should remain only if confirmed as the intended business policy.

## Calculation precision and reconciliation

Use Decimal with a defined scale throughout, or integer minor units plus exact rate representation. Never multiply money as binary float and then attempt to recover precision. Reject NaN, infinity, unsupported currency and out-of-range inputs.

Round at a documented boundary (recommended recipient/currency total). Distribute cent residuals by deterministic largest remainder across eligible positive lines, with stable source-line IDs. Never place the entire residual on an arbitrary last line that becomes negative.

Required invariants:

- Sum of rounded lines equals recipient entitlement.
- Sum of recipient entitlements equals internal calculated liability, with customer liability separately reconciled.
- If policy defines a pool, allocations equal that pool; if additive, a deliberate combined budget check applies.
- Settlement allocated amount cannot exceed approved available liability.
- Every refund/credit reduction references original bases and all affected recipients.
- A negative balance after an already-paid reversal is an explicit receivable/recovery state, not a silently negative payable.

## Settlement and duplicate-payment prevention

Use prepare → approve → reserve → dispatch (if integration exists) → confirm/failed states, with the exact approval requirements chosen by the business. The current code does not integrate bank payout execution, so do not imply that a “mark paid” action transfers funds.

An atomic reservation must verify recipient, currency, payable state and available balance before any external payment. Unique client idempotency key and provider transaction reference prevent repeated settlement. Every retry rechecks state; provider response ambiguity stays in reconciliation rather than creating a new transfer.

For manual settlement, require evidence/reference and immutable settlement entries. A correction to a wrong paid amount must append a correcting entry; never replace the historical cumulative value. Prevent payouts to cancelled/deleted/unapproved liabilities and reject overpayment unless separately approved as a different financial operation.

## Adjustments, recalculation and historical immutability

- Freeze original OC, commercial base, recipient identity/role/manager, configuration version, calculation engine version, effective timestamp, currency/rate and results.
- A policy change applies to new qualifying versions/events only.
- A commercial amendment creates a new source version and explicit adjustment, not an overwrite.
- Recalculation is preview first: original result, proposed result, reason, affected recipients, delta, receipts/payouts and approval requirements.
- Publish accepted recalculation as a new version plus signed delta postings. Preserve prior results and references permanently.
- Refund/credit logic applies every affected recipient's original rate/band rules, not first matching product. Enforce cumulative credited base bounds.
- Receipt void after payment creates a review/recovery event; never erase paid history.
- Guard maintenance tools against both modern order_confirmations and legacy orders parents. Review orphan classification read-only before any cancellation.

## Authorization and audit

Centralize policy for configure, publish, calculate, approve, settle, cancel, refund, and repair. The existing mismatch—Superadmin-only individual settings but incentives.manage default-rule mutation—must be an explicit choice.

Enforce authority at backend service boundaries with current actor identity, resource scope and transaction-fresh state. Hidden UI buttons are not controls. Customer bearer details should retain independent visibility.

Audit successful transitions with actor, target recipient, source/version, old/new state, rule version, amount/currency, reason, timestamp, correlation and idempotency key. Log blocked sensitive attempts without financial mutations. Use append-only financial events; audit rows must not be the only recoverable financial ledger.

## Reporting and background processing

All list/detail/dashboard/export views should read the same entitlement/settlement projections. Parent and recipient totals must reconcile after credits, partial payouts, cancellation and refunds. Return explicit pagination and filter-aware totals; do not sum at most500 fetched parents as a complete company balance.

GET must not perform financial writes. Separate due-status projection from eligibility transitions; schedule a retryable worker if stored aging is required. Derive due/overdue from immutable dates for display where possible.

Use outbox delivery for email and accounting integration. Worker retries need event idempotency; they must never re-rate history against current configuration.

## Recommended delivery sequence

1. Confirm business rules and create a read-only authorized data inventory; identify exact deployed version and duplicate/orphan/partial financial records.
2. Add characterization tests and defect reproductions. Protect receipt ordering, currency bases, cancelled-state guards, rounding, recipient totals and payout bounds first.
3. Introduce canonical money/base/rule resolution and versioned snapshots behind an explicit migration plan.
4. Add transactional entitlement/settlement records and central transitions, preserving legacy read adapters.
5. Implement any newly approved slab semantics and compare shadow calculations against frozen fixtures.
6. Migrate only with preview, backup, count/amount reconciliation and explicit approval. Preserve paid records; correct with delta postings.
7. Switch reports to reconciled projections; then retire compatibility writes and dangerous maintenance assumptions.
8. Validate deployed behavior and recovery procedures separately before declaring production corrected.

## Acceptance tests for the eventual implementation

Test flat versus progressive boundary cases, first-band gaps, highest band, overlap rejection, conflicting specificity, dated rules, legacy migration, disabled/inherited configurations, each category/currency and per-recipient caps.

Test both receipt/finalization orders; partial/full/overpayment and void; converter versus salesperson; manager changes/inactivity; customer bearer separation; same-source duplicate requests; transaction abort between parent/child writes; multiple workers activating/paying concurrently.

Test cent residuals across many tiny lines with no negative allocation, mixed category rates, discount/freight/tax base definitions, non-finite inputs, credit adjustments across all recipients and already-paid recoveries.

Test unauthorized direct API/service calls, scoped report privacy, idempotent payout retries, immutable historical versions, preview-only recalculation, audit completeness and reconciliation of every recipient total to the ledger.

No redesign or application fix has been implemented in this task.
