# Moneda Commission & Incentives — Step 1 implementation plan

Date: 2026-12-01. Source baseline: main at 1af03028b1c7784ac428cbc862b485cbb01e5f68.

**Planning only. No Step 2 work is authorized or started by this document.** Read the [Step 1 audit](moneda-commission-step1-audit.md) for verified behavior, exact API/collection map and defect IDs.

## Approval gates

The existing checkout has no “Eligible for Settlement” status, settlement predicate or immutable recipient payout ledger. A future eligible state must be explicitly defined. ACTIVE and DUE must not be renamed as eligibility without an approved contract.

Business decisions required:

| Decision | Choices requiring approval; current behavior |
| --- | --- |
| Recognition/eligibility | Final OC alone, any verified receipt, full collection, proportional collection, separate commission approval, maturity requirement. Current activation accepts any confirmed receipt once parent exists; /pay bypasses activation/maturity. |
| Maturity | Keep30 days from first confirmed receipt, full-payment date or another date; timezone/calendar and overdue behavior. Current date derives from first successful activation. |
| Beneficiary | Converter versus assigned salesperson; when identity/manager/role is frozen; inactive staff; reassignment before finalization. Current branch uses conversion role and manager ID, rates from current account. |
| Allocation | Additive employee/manager rates versus split pool; combined cap; direct manager or hierarchy. Current amounts are additive and uncapped in combination. |
| Base/currency | Discounted EUR net, treatment of freight, taxes, adjustments and selected currency; authoritative historical fields and missing-data handling. Current internal/customer base paths differ. |
| Rules/slabs | Preserve flat per-line rates or introduce numeric bands; metric, period, progressive versus flat, bounds/overlaps, effective versions and ceiling exceptions. No current numeric slabs exist. |
| Settlement | Partial payouts, recipient grouping, manual evidence/reference, independent approval, self-approval, overpayment handling and customer-bearer payments. Current parent paid_amount is simply replaced. |
| Reversal | Receipt void, order cancellation, credit/refund limits, cross-recipient reductions, already-paid recovery and reinstatement policy. Current behavior is incomplete. |
| Authority | Keep permission-based default-rule management (seeded Admin included) or restrict to Superadmin; individual overrides already Superadmin-only. |
| Legacy history | No silent recalculation. Which records, if any, may receive approved corrections? Who approves deltas and verifies ambiguous historic payout evidence? |

Safe defaults for design discussion are fail-closed settlement, immutable historical snapshots, signed correcting entries and no automatic payouts. These are recommendations, not permission to change rates or financial policy.

## Dependencies and allowed scope

Recommended sequence: Step2 calculation contract and tests → Step3 lifecycle and atomic publication → Step4 recipient ledger/history compatibility → Step5 guarded settlement/reversals → Step6 UI/report reconciliation and rollout validation.

Approval of each step should specify its exact subset of files, invariants and outstanding business decisions. New filenames below are proposed locations, not existing files or commitments to a broad refactor.

Do not change quotation prices, order commercial rules, customer CRUD, PDFs, authentication, permissions or device/session code as a side effect. If a narrow event hook in order/receipt handling is required later, explicitly approve it as a commission integration boundary; preserve all unrelated behavior and source snapshots.

Every implementation step works on existing main, preserves unrelated dirty files, and has no automatic commit, push, deployment, production/development data correction or migration. Those require their own explicit authorization. Completion of a step stops before the next.

## Step 2 — canonical calculation contract, money and characterization tests

**Objective:** correct newly calculated commission arithmetic under approved existing policy, without historical recalculation or a new slab system.

Likely existing files:

- backend/app/finance/service.py:money, _line_amount, build_incentive_lines, build_internal_incentive_lines, customer_incentive_snapshot.
- backend/app/services/business_logic.py:incentive_base_amount and resolver effective-date/base contract.
- backend/tests/test_business_restructure.py and backend/tests/test_api.py, narrowly selected commission cases.
- Proposed backend/tests/test_commission_calculation.py for focused pure calculation/rounding tests.

Implementation proposal:

- Capture current valid examples and defect fixtures first.
- Define canonical currency/base resolution with explicit missing/ambiguous-data failure; do not change pricing engine outputs.
- Carry Decimal or exact minor units through arithmetic, rejecting nonfinite values.
- Replace last-line residual with deterministic distribution preserving totals and nonnegative components.
- Keep existing rates and recipient rules unless a specific policy change is approved.
- Add calculation provenance sufficient to distinguish new corrected calculations from legacy ones; existing snapshot reads remain untouched.
- If slabs are requested, produce a separately approved contract before implementing them.

Tests: EUR/master/display divergence, rate0 and missing config, customer freight/base policy, category mixtures, four tiny lines, deterministic ties, all line totals versus recipient totals, negative/nonfinite inputs and preservation of old snapshot outputs on read.

Exit: approved examples and new calculations reconcile; no existing record, rate or payment changes.

Risk/rollback: canonical base selection may change new non-EUR accruals. Gate with approved fixtures and comparison output. Rollback the new calculation version for future records only; do not restore older code that rewrites already published corrected snapshots.

## Step 3 — event-order-independent lifecycle and atomic publication

**Depends on Step2 and approved receipt/approval/maturity policy.**

Likely existing files:

- backend/app/finance/service.py:create_incentive_for_order, activate_incentive, payment_rollup, sync_order_payment_state, recompute_incentive_totals.
- backend/app/finance/routes.py:confirm_payment and confirm_incentive_payment; void receipt event integration only if approved.
- backend/app/orders/routes.py:finalize_order, only commission publication/reconciliation boundary.
- backend/app/repositories/store.py, only transaction/uniqueness support if necessary.
- backend/tests/test_api.py and proposed backend/tests/test_commission_lifecycle.py.

Implementation proposal:

- A central service reconciles approved eligibility from final source plus verified receipt events.
- Both receipt-before-finalization and finalization-before-receipt use the same command and canonical working/final OC linkage.
- Publish OC commission snapshot, allocations and event marker transactionally; respect existing source uniqueness.
- Reject terminal cancelled state; do not reuse unrestricted activation as reinstatement.
- Separate recognition, approval, maturity and settlement concepts; introduce only approved states.
- Resolve config validation errors to a deliberate API response, with no partial children.
- No startup replay/backfill of historical incentives. A later explicit audited correction process handles legacy gaps.

Tests: both event orders, partial/full collection, duplicate confirmations, missing parent, cancelled/paid invariants, compatibility source/final IDs, transaction abort after each write, retry and worker contention. Test non-Advance dispatch and Advance payment gates remain unchanged.

Exit: same approved eligibility regardless of event ordering; no partial newly published financial set; current commercial workflows preserved.

Risk/rollback: transactions require a compatible database topology. Fail closed if unavailable; never silently fall back to nontransactional writes. Database integration tests must use a separately approved isolated test target, not development/production. Old/new event handling must coexist safely until rollback risk is resolved.

## Step 4 — recipient balances and immutable financial history

**Depends on Step3 publication identity and recipient policy.**

Likely existing files:

- backend/app/finance/service.py:creation/recompute and calculation-to-entitlement mapping.
- backend/app/finance/routes.py:_serialize_incentive_for_actor, _internal_allocation_views, _allocation_snapshot_views, list/detail handlers.
- backend/app/repositories/store.py:explicit new ledger indexes.
- Proposed backend/app/finance/ledger.py and backend/tests/test_commission_ledger.py.
- Existing backend/repair_incentive_snapshot.py and backend/cleanup_orphan_incentives.py: disable unsafe classification/rewrite assumptions or add guarded preview support, only if explicitly in scope. Do not execute them.

Suggested new structures: versioned calculation, recipient entitlement, signed adjustment, settlement and settlement-item records. Final collection names/schema must be reviewed before changes.

Implementation proposal:

- Preserve original incentive and line snapshots as legacy evidence.
- Record new per-recipient/currency liability postings with policy/calculation/source version.
- Distinguish employee, manager and customer bearer liabilities.
- Derive gross, adjusted net, reserved, settled and outstanding from immutable entries.
- Do not infer historic per-recipient payment splits from parent paid_amount. Ambiguous rows remain legacy/unreconciled and blocked from new settlement until reviewed.
- Read adapters expose legacy records without silently converting them into approved entitlements.
- Any eventual migration is preview-only until separately approved; store proposed mapping and balance discrepancies, never replace originals.

Tests: sum of child entitlements equals internal liability, customer separation, partial legacy evidence, missing child rows, role/rate changes preserving history, no writes from report reads, privacy and complete audit references.

Exit: parent/recipient reconciliation is explicit; legacy ambiguity is visible; no historical financial values overwritten.

Risk/rollback: old code may not understand new postings. Preserve compatible read paths and irreversible-event identities; rollback may need to disable new posting/settlement rather than remove ledger records. No destructive downgrade or delete-based rollback.

## Step 5 — eligibility enforcement, settlement and reversals

**Depends on Step4 ledger, Step3 lifecycle, and approved eligibility/refund/authority policies.**

Likely existing files:

- backend/app/finance/routes.py:pay_incentive, cancel_incentive, create_credit_note, void_credit_note, receipt void integration.
- backend/app/finance/service.py:central transition/reconciliation helpers.
- Proposed backend/app/finance/settlements.py (or keep these services in existing module if smaller).
- backend/app/repositories/store.py for unique idempotency/reference identities.
- backend/tests/test_payment_oc_deletion_flow.py, backend/tests/test_order_deletion.py.
- Proposed backend/tests/test_commission_settlement.py and backend/tests/test_commission_reversals.py.
- backend/app/orders/routes.py deletion integration only if required and separately scoped.

Implementation proposal:

- Enforce approved eligibility on backend and direct service calls using fresh state, resource scope and recipient/currency balance.
- Require positive valid amount, approved eligible liability and available balance; block cancelled/orphan/previously consumed entries.
- Atomically reserve/record recipient settlement with idempotency key and evidence/reference.
- Repeated identical request returns same settlement, never another posting. Conflicting key/payload rejected.
- Correct a recorded payment through signed reversal/correction, never by replacing paid_amount.
- Credit/refund affects all original recipient entitlements according to their frozen bases/rates; enforce cumulative base bounds.
- Already-settled reversals create recovery/review entries under approved policy.
- Customer settlement is independent and uses existing visibility/privacy constraints.
- Do not add bank transfer integration or send real payments in this scope.

Tests: unauthorized API/service attempts, pending/early/cancelled/paid/orphan rows, partial settlement, repeat idempotency, concurrent over-reservation, amount bounds and nonfinite data, all-recipient refund, receipt void, credit-note void, paid recovery and unchanged unrelated deletion guards.

Exit: eligible/settled/outstanding reconcile and duplicate requests cannot consume liability twice.

Risk/rollback: financial writes cannot be erased safely. Disable new settlement if needed; preserve entries and resolve through reviewed corrections. No automatic historic refunds or transfers.

## Step 6 — UI, reports, exports and controlled readiness validation

**Depends on Steps2–5 and approved display terminology.**

Likely existing files:

- frontend/src/pages/finance.ts:incentivesPage/customerIncentivesPage/creditNotesPage and payout views.
- frontend/src/pages/incentive-configurator.ts:approved contract wording and version context.
- frontend/src/api/index.ts and frontend/src/types/domain.ts:aligned payloads/DTOs.
- frontend/src/state/store.ts only if route separation is required.
- backend/app/finance/routes.py:read-only scoped pagination/summary/export contracts.
- backend/app/reports/routes.py only for a separately approved commission export; preserve existing reports.
- Frontend focused tests in frontend/tests; proposed commission browser tests using mocked data.
- Relevant backend scope/report tests and new ledger integration tests.

Implementation proposal:

- Present pending, eligible, reserved, settled and outstanding only when the approved backend contract defines them.
- Distinguish customer receipt status from commission payout status.
- Show per-recipient reconciled balances and source versions; no browser calculation determines settlement authority.
- Server-side filter/pagination totals and authorized commission export use the same ledger projection.
- Align compatibility API payloads or retire them deliberately; no hidden button as authorization.
- Review inaccurate historic provenance labels without changing original commercial snapshots.
- Prepare a read-only data inventory/migration preview and reconciliation checklist. Do not execute any data correction or deploy as part of this plan.

Tests: API/UI parity, correct rates/decimals, due-date boundaries, settled history, scoped privacy and exports, pagination totals, empty/error states, desktop/mobile flows, cancellation/refund display and no frontend bypass.

Exit: source-verified totals reconcile, relevant suites pass, read-only preview reviewed, rollback plan approved. Local/mock results do not prove production behavior.

Risk/rollback: a new UI over old server contracts can mislabel finances. Version contracts and disable unsupported actions. Reverting UI must not revert the ledger or recalculate history. Production verification and any rollout require a later explicit authorization.

## Proposed future-state flowchart — requires approval

All recognition, maturity, approval, allocation, slab and refund decisions below are proposals pending business approval. The chart is not current behavior.

~~~mermaid
flowchart TD
    P["Approved versioned policy and recipient/base rules"] --> CALC["Pure master-currency calculation; deterministic rounding"]
    OC["Final OC source version"] --> CALC
    CALC --> PUB["Atomic immutable calculation and recipient entitlements"]
    PUB --> REC["Idempotent lifecycle reconciliation"]
    BANK["Verified receipt / void / refund events"] --> REC
    REC --> DEC{"Approved collection, maturity and review criteria met?"}
    DEC -->|No| PEND["Pending or held; reason visible"]
    DEC -->|Yes| ELIG["Eligible liability by recipient and currency"]
    ELIG --> REQ["Authorized settlement request plus idempotency key"]
    REQ --> CHECK{"Fresh balance and transition valid?"}
    CHECK -->|No| REJECT["Reject; no financial mutation"]
    CHECK -->|Yes| RES["Atomic reservation and manual settlement evidence"]
    RES --> PAID["Immutable settlement items; outstanding recalculated"]
    PAID --> REFUND["Approved reversal or correction event"]
    ELIG --> REFUND
    REFUND --> DELTA["Signed adjustment; preserve original history"]
    DELTA --> REC
    PUB --> REPORT["Read-only scoped ledger reports"]
    PAID --> REPORT
    DELTA --> REPORT
~~~

## Validation and preservation record

Step1 executed source/document reads and static checks only. No pytest, browser tests, synthetic financial runtime probe or application startup was executed. The earlier18 assertions remain prior evidence; they are not counted as this step's results.

Documentation checks verify local links, Mermaid fence structure and named source symbols, not rendered diagram layout or production financial behavior. Final Git/hash checks verify only the two allowed new documents were added by this step and existing dirty files stayed intact.

Results: both document link/fence checks passed; 34 backend source-symbol references verified; git diff --check passed; index empty; main unchanged. SHA-256 hashes matched for all three prior audit documents and the unrelated quotation-template edit. No runtime test results are claimed for Step1.

Stop after Step1. Obtain business decisions and explicit Step2 authorization before editing application code, tests, schemas, permissions, configuration or data.
