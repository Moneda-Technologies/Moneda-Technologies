# Moneda Commission System — Step 4 ledger report

Date: 2026-12-01 (Asia/Calcutta). Branch main; base commit 1af03028b1c7784ac428cbc862b485cbb01e5f68. Steps2–3 remain uncommitted and preserved.

**Step4 only. No settlement/payout/debit/reversal implementation, frontend redesign, real database access, migration, data correction, commit, push, VPS access or deployment.**

## Existing model verified before changes

Read the Step1 audit/implementation plan, Step2 calculation report and Step3 lifecycle report, then inspected current source and its complete uncommitted dependency changes.

| Existing collection / consumer | Actual financial role |
| --- | --- |
| incentives | Parent per OC with embedded recipient/line/rate/base/amount snapshots; mutable gross/net/paid/deduction/remaining and lifecycle fields |
| incentive_allocations | Per-line recipient records and allocation_key; Step2 exact decimal/provenance fields and Step3 source/publication references; not a movement ledger |
| orders / order_confirmations | Working/final commercial source, source_order_id/final_oc_id, immutable final pricing and converter/manager context |
| payments | Verified customer receipts and review history; not employee settlements |
| credit_notes / incentive_adjustments | Parent-level credit deductions; no complete recipient correction ledger |
| user_bank_details | Bank metadata; no evidence of transfer execution |
| audit_logs | Action/actor/time/source metadata; not the authoritative monetary balance |
| finance/routes.py and frontend finance views | Existing APIs group line snapshots; legacy recipient net/paid fields can repeat parent figures and do not form reconciled individual balances |

The application used a **mixture of immutable calculation facts and mutable calculated totals**, not a true append-only transaction ledger. A field called net_payable_incentive or remaining_amount was not treated as an authoritative recipient balance.

Historical source shapes were verified in existing test_api.py, test_payment_oc_deletion_flow.py and the source builders: legacy order_id/oc_id aliases, missing line arrays, numeric gross/paid fields, allocations without exact values, and legacy status strings. No production or development records were queried.

## New ledger architecture

New collection: **commission_ledger**. One insert-only ACCRUAL movement per published recipient/calculation line. No update/delete/repair route or balance cache.

The ledger records already calculated Step2 facts; it never resolves a rate, calculates base×percentage again, reprices a source or creates a parallel calculation snapshot system.

Each entry contains:

- Stable _id, source_entry_key, schema_version and entry_type=ACCRUAL.
- Recipient ID and explicit recipient_category.
- source_order_id, source_oc_id, source_incentive_id, source_product_line_id where applicable, allocation_line_id and source_allocation_key.
- calculation_snapshot_reference pointing to the existing incentives document/line, engine version and configuration fingerprint.
- original_percentage_decimal, calculation_base_decimal, currency and amount_decimal copied from exact snapshot fields.
- Actual entry created_at, created_by_user_id and audit action/actor/source-operation reference.
- source_operation_id reused from Step3 publication.

Employee/manager product-line references point to the original commercial line. The customer incentive is order-level; its source_product_line_id is null and its allocation-line reference remains customer-incentive. No fictitious product is invented.

New source/OC/parent/allocation graphs receive commission_ledger_version=1 within the same transaction. Old graphs are not backfilled or stamped on read/retry.

## Recipient categories and identities

| Category | Recipient identity | Balance rule |
| --- | --- | --- |
| EMPLOYEE_COMMISSION | Frozen Step2 recipient_user_id | Independent employee accrual total |
| MANAGER_COMMISSION | Frozen Step2 manager recipient_user_id | Independent additive manager accrual total |
| CUSTOMER_INCENTIVE | Namespaced deterministic customer-bearer configuration identity | Separate customer incentive bucket; never included in internal commission gross |

Customer bearer identity derives from existing frozen customer ID, bearer name and designation. It is explicitly a **snapshot configuration identity**, not a fabricated user account or verified natural-person/bank-beneficiary identity. Same customer with different frozen bearer details produces different buckets; identities are not silently merged. A later payout-beneficiary mapping requires explicit approved evidence/policy.

Category is part of every movement/group identity, even if one person appears under different historical roles. No current-role lookup reassigns old money. Historical recipient IDs remain readable after an account is removed.

Manager-created sources retain Step2's manager-only internal behavior. No additional employee movement is invented. Existing fixed percentages, scope selection, additive rates, separate customer incentive, EUR bases and rounding rejection are unchanged.

## Atomic publication, uniqueness and idempotency

Step3 remains the transaction coordinator.

1. Lock/validate persisted source under Step3's Mongo snapshot transaction.
2. Run Step2 calculation and insert parent/allocation snapshots as before.
3. Attach publication/source/version references.
4. Append the complete ledger set while the final OC is still privately PUBLISHING inside that transaction.
5. Validate exact ledger membership and facts, then perform existing activation/source/quote/audit completion.
6. Commit financial graph and ledger together. A ledger/audit/write failure aborts the whole publication, including source finalization and counters.

Entry _id is deterministically derived from ACCRUAL + publication operation + recipient category + recipient identity + allocation-line identity. Mongo's mandatory unique _id constraint provides uniqueness without a new startup index migration. Step3's cross-worker source-document conflict boundary remains in place.

Existing entries are compared with expected immutable facts; they are never updated on retry. A conflicting ID/source produces a review-required error.

The append hook is not a repair command: once its final source is committed, it only validates existing entries and returns. A missing committed entry cannot be silently backfilled even by calling the internal hook in a transaction.

A new ledger-versioned graph must have consistent source/OC/parent versions. A partial/missing version cannot bypass validation by appearing to be an older graph. Legacy graphs with no ledger version remain compatible and are reported, not migrated.

No payout request, reserve, approval, transfer, settlement debit, refund or correcting movement is created.

## Exact amounts and currency handling

Only explicitly versioned Step2 exact decimal string fields supply new ledger amounts/base/rates. Numeric compatibility mirrors are not reparsed into supposedly exact ledger history.

Decimal parsing, rate validation, currency precision and sums reuse Step2 calculation helpers. Ledger code only validates or sums recorded facts; it does not reapply percentages.

Canonical new commission snapshots must explicitly use EUR. Reconciliation keeps any observed EUR/USD/INR movement totals in separate currency groups and flags foreign/mismatched movements; it performs no FX conversion. Invalid currency, nonfinite values, numeric-only ledger amounts or excess currency precision are quarantined as discrepancies, not silently rounded into a valid balance.

Signed calculation facts retain their signs. This does not introduce a refund/reversal workflow or settlement debit type.

The ledger cannot recover precision already lost by upstream legacy commercial numeric fields. Its exactness concerns the explicitly captured Step2 facts, not a claim to reconstruct unknown originals.

## Balance derivation and cache policy

Canonical group key:

    (recipient_category, recipient_id, currency)

For each group:

    recorded_accrual_decimal = Decimal sum of valid ACCRUAL amount_decimal entries

No persistent balance cache, balance-update endpoint or automatic cache rebuild exists. Entries are the source; the read model is derived afresh under a consistent snapshot transaction.

Balances are explicitly labeled **RECORDED_ACCRUALS_ONLY**. They are not cash, net payable, outstanding after payment, settlement eligibility or funds available to transfer.

Duplicate recorded movements are not silently deduplicated out of history: reconciliation reports them, shows the recorded sum and marks review required. Malformed entries are returned in diagnostic data and excluded from valid monetary sums; the report is incomplete/review-required.

Legacy parent paid_amount, credit_note_deduction, net_payable_incentive and remaining_amount remain compatibility fields. They are not imported as recipient ledger debits or authoritative cached balances. Existing UI/report DTOs are unchanged; their known legacy settlement/balance limitations are not claimed fixed here.

A cancelled source leaves its original immutable accrual intact. Reconciliation flags the need for a future adjustment rather than deleting or reversing it in Step4.

## Read-only reconciliation

ledger.reconcile_ledger uses Step3's atomic adapter for a **read-only consistent snapshot**. It does not call lock_source, update metadata, append audit events, publish entries, recalculate commissions or write caches.

It compares published exact calculation facts, source Order/final OC links, source line references, incentive allocations, ledger identities/amounts/currencies and grouped balances.

Discrepancies include:

- Missing, unexpected, duplicate or orphaned ledger movements.
- Missing idempotency/source/product-line/allocation references.
- Duplicate publication-operation references and inconsistent ledger versions.
- Unknown legacy precision or unsupported entry schema/type.
- Snapshot, recipient, amount and currency mismatches.
- Allocation amount/currency/source mismatches.
- Expected snapshot totals versus actual recorded per-recipient/currency totals.
- Cancelled/deleted source requiring review.
- Parent payment, payout reference or deduction activity not represented by this accrual-only ledger.

The mechanism reports problems and raw historical observations. It never fabricates recipients, rate snapshots, source IDs, settlement splits or exact historical numbers.

Collection reads page through the full set rather than silently truncating to500 records. A1005-entry test covers page traversal.

### Backend APIs

New read-only Superadmin review APIs, under both /api and /api/v1:

- GET /commission-ledger — entries and derived accrual balances; optional exact recipient_id, recipient_category and currency filters.
- GET /commission-ledger/reconciliation — discrepancies, balances and raw legacy observations.

Both use existing login/device/session checks and canonical Superadmin role. No role definitions/permissions were edited and no new staff/customer-wide disclosure policy was introduced.

All58 pre-existing finance route/helper definitions were AST-verified unchanged. No old endpoint was redirected to a migration, ledger writer or recalculation. The new views do not fix or silently reinterpret old recipient paid/net DTOs; UI and broader report integration remain later work.

## Historical compatibility and corrections

- Prior records are not recalculated, overwritten, converted or deleted.
- Legacy order_id/oc_id references, missing optional line arrays and existing recipient IDs remain readable.
- Legacy numeric or unversioned string amounts are reported literally as observations with unknown precision. They do not generate new exact balances or entries.
- Existing exact Step2/Step3 snapshots without a ledger version are identified as unpublished/missing-ledger history. Even an otherwise valid publication retry does not backfill them.
- Old percentage and allocation snapshots are retained; current rate/account changes do not alter entries.
- Missing source evidence or ambiguous recipient/settlement information remains a discrepancy for explicit review.

Any future historical correction must use approved evidence, an explicit preview and traceable signed entries referencing the original source/movement. No such correction/reversal handler or entry type is implemented here.

## Exact files and collections affected

| File | Step4 change |
| --- | --- |
| backend/app/finance/ledger.py | New append-only accrual model, strict source facts, derived balances and read-only reconciliation |
| backend/app/finance/publication.py | Add ledger hook/version verification to existing atomic publication/allocation validation |
| backend/app/finance/routes.py | Add two Superadmin-only read APIs; existing handlers unchanged |
| backend/tests/test_commission_ledger.py | 51 focused cases, using existing MemoryStore/lifecycle fixtures |
| docs/audit/moneda-commission-step4-ledger-report.md | This report |

New collection commission_ledger; new publication audit entries in existing audit_logs. Existing orders, order_confirmations, incentives and incentive_allocations receive ledger-version bookkeeping only on new publication inside Step3's transaction. No new balance collection, schema migration command, secondary index migration or historical data correction.

The Step2 calculation engine, service, business rules, Step3 transaction adapter and all previous tests/docs/unrelated work remain intact. Sixteen baseline files were byte-for-byte unchanged; the two shared files were extended only at the documented publication hook/validation sites and new read APIs.

## Tests executed

All tests used isolated MemoryStore/TestConfig or existing mocked Mongo session contracts. Dotenv loading/outbound sockets were disabled, database/provider environment configuration cleared, synthetic secrets used and temporary artifact paths isolated. No persistent development/production database or real external service was used.

| Run | Actual result |
| --- | --- |
| Initial focused ledger suite | 40 passed |
| Expanded focused ledger suite | 45 passed |
| Selected Step2/Step3/ledger + existing regression run | **219 passed,86 deselected** |
| Expanded Step2/Step3/ledger focused run | **165 passed** (72 calculation +45 lifecycle +48 ledger) |
| Final ledger suite after committed-source validation-only guard | **48 passed** |
| Malformed-reference robustness extension | 50 passed,1 failed; an unhashable invalid source ID was exposed and handled as a discrepancy |
| Final ledger suite including malformed-reference handling | **51 passed** |
| Preservation/syntax/whitespace checks | Passed; existing route/helper definitions retained; reconciliation contains no writer calls |

Relevant existing regression selection covered business configuration, pricing, customer profiles, cancellation/deletion and applicable API cases. The86 deselections include the15 known pre-existing failures documented and baseline-reproduced in Step2, plus unrelated API cases. No new failing test remained and no unrelated full suite was repeatedly run.

Focused coverage includes employee/manager/customer separation; manager-created behavior; multiple lines; very large exact amounts; duplicate/concurrent publication; insert-only retries; ledger failure rollback of the full Step3 graph/counters; missing/orphan/duplicate references; amount/currency/version mismatches; currency-separated totals; unknown legacy precision; read-only writer-spy/deep-equality checks; old API lookup; historical account removal; rate changes and activation preserving ledger rows; cancellation/old-payment review flags; both API prefixes and authority denials.

Deferred: real Mongo replica-set rollback/failover/unknown-commit/multi-process tests, live topology checks, production financial inventory, browser/full consolidated acceptance, and payout/adjustment testing.

## Publication-to-ledger diagram

~~~mermaid
flowchart TD
    S["Step3 transaction: lock and validate source"] --> C["Existing Step2 calculation snapshots"]
    C --> A["Parent and recipient allocations"]
    A --> L["Append deterministic ACCRUAL entries in same transaction"]
    L --> E["Employee commission bucket"]
    L --> M["Manager commission bucket"]
    L --> B["Customer bearer incentive bucket"]
    E --> V["Validate complete graph, exact facts and identities"]
    M --> V
    B --> V
    V --> COMMIT["Commit source, OC, snapshots, ledger and audit together"]
    L -->|Failure| ABORT["Abort all financial writes; retry same source"]
    COMMIT --> R["Read-only snapshot reconciliation"]
    OLD["Historical snapshots / numeric observations"] --> R
    R --> D{"Exact references, amounts, currencies and totals match?"}
    D -->|Yes| BAL["Derived recorded accruals by category, recipient and currency"]
    D -->|No| REVIEW["Discrepancy report; no repair or recalculation"]
    REVIEW --> FUTURE["Explicit later correction / settlement design approval"]
~~~

## Known limitations and Step5 dependencies

- Recorded accruals are not a net liability after cancellation/refund/payment and must not be used as settlement eligibility. Those states are deliberately not invented.
- Existing payout endpoint and parent-level credit/paid fields remain unchanged. Step5 must introduce guarded recipient settlement and auditable adjustments before treating these accrual balances as spendable/payable.
- Customer-bearer keys identify frozen configuration buckets. Verified beneficiary identity and any mapping/merging policy require approval.
- Legacy missing precision/recipients/payment allocations cannot be guessed; no automatic import/backfill.
- Append-only is enforced by the application write surface, not WORM storage or newly configured database ACLs. Direct privileged database edits can still occur; reconciliation detects inconsistencies.
- Mongo transactions remain mandatory and fail closed without support. No live topology or new-collection provisioning was verified. Some sharded deployments may require separately approved collection provisioning before transactional first publication.
- Only Mongo's existing unique _id index is relied on for ledger identity; high-volume source-operation/reconciliation query indexes and performance validation are deferred, not silently created on startup.
- Snapshot reconciliation scans all relevant records for correctness; no persistent report cache or repair job was introduced.
- UI/report migration, settlements, debits, corrections/refunds/reversals, eligibility and production rollout remain Steps5–6.

**Step4 stops here. Step5 has not begun.**
