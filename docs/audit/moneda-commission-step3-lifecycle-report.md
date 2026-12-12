# Moneda Commission System — Step 3 lifecycle report

Date: 2026-12-01 (Asia/Calcutta). Branch: main. Base commit: 1af03028b1c7784ac428cbc862b485cbb01e5f68. Step2 and other existing uncommitted work were preserved.

**Step3 only: consistent commission publication and receipt-driven activation. No settlement, recipient-ledger or reversal redesign. No commit, push, deployment, VPS/database access or real-data correction.**

## Source inspection and previous defects

Read the Step1 audit/plan and Step2 calculation report, inspected the uncommitted Step2 implementation and followed the actual order/receipt callers.

Previously, finalize_order inserted the OC, parent incentive and allocations sequentially, deleted only the OC on a financial failure, then updated source/quotation links. Its process-local lock and unique indexes did not make the group atomic. Existing final OC lookup could return success before validating its required financial records.

confirm_payment separately marked a receipt confirmed, attempted activation and updated invoice rollups. Advance orders require full confirmed payment before finalization, so that activation often ran before any commission existed. Finalization never replayed receipts. Non-Advance orders supported activation on a partial confirmed receipt. Compatibility activation required identical payment/order IDs and therefore missed the working-Order/final-OC relationship.

Cancellation/receipt void and stale working-order writes were not coordinated with publication. A cancelled parent could be reactivated; voiding a receipt could leave activated commission behind. Payout and complete reversal defects identified in Step1 are deliberately still deferred.

## Existing triggers and callers

Both /api and /api/v1 route registrations remain supported.

| Event / endpoint | Source path and functions | Records/callers |
| --- | --- | --- |
| Quotation creation | quotations/service.py:QuotationService and pricing engine | Commercial quote only; no earned commission. Existing frontend unchanged |
| POST /quotations/<id>/convert-to-order | orders/routes.py:convert_quotation | Editable orders with converter/manager/source/commercial snapshots. Existing conversion behavior retained |
| Working item/metadata changes | orders/routes.py:_update_order, item handlers, _recalculate_working_order, _replace_working_order_items | Server commercial pricing unchanged; guarded writes now prevent stale mutation after finalization |
| POST /orders/<id>/materials-ready | orders/routes.py:mark_materials_ready | Existing non-Advance readiness gate; guarded source update |
| POST /orders/<id>/finalize | orders/routes.py:finalize_order → publication.publish_final | Superadmin-only atomic OC/commission publication; PDF/archive after commit |
| POST/PATCH /payments; /payments/<id>/submit/reject/void; DELETE /payments/<id> | finance/routes.py respective handlers → publication.atomic_request | Existing permissions and review states; scoped source lock and transaction for DB-only commands |
| POST /payments/<id>/confirm | finance/routes.py:confirm_payment → publication.confirm_receipt | Superadmin confirms receipt, invoice rollup and activation in one transaction; email after commit |
| Employee/manager calculations | finance/service.py:create_incentive_for_order, build_internal_incentive_lines, build_incentive_lines | Same Step2 fixed percentages and creator branches; no extra employee allocation on manager-created orders |
| Customer incentive | finance/service.py:customer_incentive_snapshot | Same Step2 separate customer liability; never added to internal gross |
| POST /incentives/<id>/confirm-payment | finance/routes.py:confirm_incentive_payment → service.activate_incentive → publication.reconcile_activation | Existing Superadmin compatibility path now resolves canonical source/final and legacy oc_id aliases; persisted verified receipts required |
| DELETE /incentives/<id> | finance/routes.py:cancel_incentive → publication.atomic_request | Existing permission/scope and unpaid cancellation policy retained, now atomic |
| DELETE /orders/<id> | orders/routes.py:delete_order → publication.atomic_request | Existing archival and unpaid cancellation in one transaction; active payments checked against final and source IDs |
| Due/read views | finance/service.py:recompute_incentive_totals; finance read handlers | Existing maturity/read semantics remain; not a new eligibility system |
| POST /incentives/<id>/pay and credit-note routes | finance/routes.py existing handlers | Payout and credit-note function definitions unchanged; not made into a recipient ledger |

The private calculation/record builder remains an internal helper, not an authorization API. Its record writes are now transactional on their own and join a caller transaction when present. Server publication authority and source gates live in publish_final; direct receipt confirmation authority lives in confirm_receipt. No new user-accessible calculation/publication endpoint was introduced.

## Corrected publication sequence

1. Begin a Mongo snapshot transaction, or isolated MemoryStore rollback transaction in tests/demo.
2. Read current Superadmin authority and read/write the source Order's commission_lifecycle_revision. That real document write provides a cross-worker conflict boundary; no production guarantee depends on a Python lock.
3. Resolve existing final/source relationships. Return the already published snapshot on a valid retry. Cancelled/deleted OCs or commissions, incomplete stored operation state, missing parents or conflicting financial records return a review conflict. No historical recalculation or automatic repair.
4. Recheck the persisted source transaction. It must be a live working Order with items. Existing Advance full-confirmed-invoice gate and non-Advance materials-ready gate remain authoritative.
5. Copy the existing persisted commercial state. Reserve its existing OC counter within the transaction. Do not reprice commercial lines.
6. Insert the final OC at a deterministic UUID derived from source ID. Its intermediate publication state is private to the transaction.
7. Call the Step2 create_incentive_for_order calculation exactly once for the new snapshot. Insert parent and every employee/manager/customer allocation.
8. Validate allocation keys, count, recipient/order references, exact amounts and internal gross reconciliation against embedded calculation snapshots.
9. Mark the complete graph with the same operation ID, source_order_id, final_oc_id and PUBLISHED metadata. This is publication bookkeeping, **not settlement eligibility**.
10. Reconcile persisted confirmed receipts. Activate once if there is a qualifying verified receipt; otherwise preserve PENDING PAYMENT. Never reread today's rates to recalculate an existing financial snapshot.
11. Mark the source finalized/locked, link the quotation, and insert financial audit entries within the same transaction.
12. Commit. Only then create/archive PDF/version artifacts. A derived-document failure retains financial history and returns an explicit document warning; it never deletes the OC or commission.

There is no externally visible partly written new OC/commission set: either the financial transaction commits or its writes abort. PUBLISHING is an internal transaction phase; PUBLISHED is the committed graph fact, not a separate financial status/maturity state.

## Receipt and activation sequence

confirm_receipt reloads the payment and current Superadmin authority, locks the same canonical source and validates source status, receipt review state, amount, EUR currency, customer and source aliases. It then changes the receipt to CONFIRMED, refreshes existing invoice rollups, reconciles activation and writes audit entries in the same transaction.

The activation service reads persisted positive confirmed receipts across source/final IDs. It requires valid confirmation timestamps and consistent customer/currency/source references. The earliest confirmed receipt (timestamp, then ID) supplies the original confirmation time for replay; the existing due interval remains confirmation+30 days. Activation records activation_payment_id.

- **Advance:** finalization still needs confirmed receipts covering the invoice. Earlier receipts are replayed when the snapshot is created, fixing the ordering defect.
- **Non-Advance:** dispatch readiness remains sufficient to publish a pending snapshot. Any supported partial positive confirmed receipt can activate it, before or after finalization.
- No confirmed receipt: pending snapshot remains pending; no ACTIVE commission is manufactured.
- Failed/rejected/unsubmitted receipt cannot activate commission. Confirmation/activation failure rolls back the receipt transition too.
- Existing activation/paid timestamps are not overwritten on retries.
- Managed employee, manager and customer allocation records receive the same activation timestamp/payment reference as their shared parent. Customer amounts remain separate from internal gross.
- The compatibility confirmed_at argument is retained for internal call compatibility but is not trusted as payment evidence; persisted receipt state is authoritative.

No new waiting period, full-payment rule for non-Advance terms, separate approval state, settlement-eligibility predicate or refund formula was introduced.

## Idempotency and interrupted operations

| Boundary | Strategy |
| --- | --- |
| Final OC identity | Deterministic source-derived _id plus existing unique source_order_id index |
| Publication identity | commission-publication:<source_id>, stored across source, OC, parent and allocation records |
| Parent/children | Existing parent order_id uniqueness, allocation_key identities and graph verification; new record writes share the transaction |
| Concurrent finalization/receipts | Same source-document revision write; Mongo write conflicts replay the transaction callback against fresh persisted state |
| Repeated confirmation | Payment ID and CONFIRMED state return an idempotent success, without another confirmation audit or second commission |
| Lost response after commit | Retry same source/payment ID; read committed existing records, return original snapshot, no new rate calculation |
| Interrupted before commit | Server transaction abort; retry starts from persisted source. No compensating deletion of financial history |
| Inconsistent historical/committed records | 409 review-required conflict; no startup repair, child fabrication or recalculation |
| Error response from DB-only command | Abort the transaction, including temporary source revision/audit writes; do not commit a partial error response |

Normal parent/line generation remains Step2's calculation implementation. Retries do not select a new policy or overwrite old financial amounts. No second commission engine, outbox, ledger or new financial collection was added.

Repeated POST /payments still follows its existing receipt-recording contract. This step deduplicates confirmation by payment ID and commission publication by source; it does not invent a bank-reference uniqueness policy or detect two independently created receipts representing the same external transfer. Payout deduplication remains a later step.

## Atomicity architecture and deployment requirements

Inspection found:

- Existing MongoStore uses PyMongo sessions-capable MongoClient.
- Existing device/user-security operations already require Mongo transactions.
- The configured URI is mongodb+srv; only its URI kind was inspected, with no credentials/hostname output and no connection.
- docker-compose.yml contains a Mongo7 service without replica-set initialization. That standalone service does not by itself prove transaction support; API configuration can point elsewhere.

The transaction adapter passes the same session to every find/list/count/insert/update/upsert/counter operation. with_transaction uses primary reads, snapshot read concern and majority write concern; PyMongo supplies transaction retry/commit retry handling.

**A replica set or transaction-capable sharded Mongo deployment is required at runtime.** A standalone/unsupported topology or driver transaction failure returns a clear503; there is no sequential-write fallback. Live topology/support was not probed because this step prohibits database access. No claim is made that deployed transactions were verified. If an unsupported database is used, these financial mutation commands deliberately fail closed until separately authorized infrastructure/configuration work supplies the required capability. No such work was performed here.

MemoryStore uses its shared RLock, a deep rollback snapshot of data and counters, and one scoped Store adapter. That validates failure/retry semantics in isolation; it is not proof of real Mongo multi-process behavior.

Transaction callback code does not send email, call WorkDrive or generate PDFs. Request-local ContextVar routing passes the transaction Store to DB-only command helpers without replacing global application extensions.

## Modification, cancellation and failure policy

- Commercial edits use conditional source writes based on persisted revision time and locked/finalized status. A stale editor receives409 rather than overwriting a finalized source.
- Existing commission directly attached to a legacy source blocks commercial mutation pending an explicit adjustment. Its snapshot is not recalculated.
- Cancelled/deleted working sources cannot publish or confirm receipts.
- Reconfirmed/retried final sources reuse the existing immutable snapshot; cancelled/deleted publication is not recreated.
- Unpaid incentive cancellation and permitted OC archival soft-cancel children and preserve parent/line/history records atomically.
- Explicit existing orphan cancellation remains supported under its existing authority/scope. It locks the orphan when no source exists; it does not manufacture a source or commission.
- A confirmed receipt backing activated/paid commission cannot be voided here;409 COMMISSION_ADJUSTMENT_REQUIRED preserves both records until an explicit reversal/recovery workflow exists.
- Deleting a final OC also checks source-linked active payments; it cannot bypass a receipt simply because the receipt carries the working Order ID.
- Existing paid/payout-linked deletion guards remain.
- Calculation/configuration failure, allocation write failure, audit write failure, counter/link failure or activation failure aborts the entire affected financial operation. Exceptions are not converted into financial success.

This is a safety hold, not a refund/reversal implementation. Future approved adjustments must be auditable and must not erase original financial history.

## Records and files affected

No new collections or migrations.

Transactional records: orders, order_confirmations, incentives, incentive_allocations, payments, quotation link fields, audit_logs and existing quotation_counters. Users are read for authority/recipient context. Customers are read for incentive/numbering context; the existing lazy customer-code assignment, when needed by OC numbering, remains inside the transaction. Commercial customer/pricing rules are unchanged.

Existing derived order_versions/order_documents/email_logs/archive behavior runs after financial commit. This step does not make external document or email delivery atomic with Mongo.

Exact Step3 files:

| File | Step3 purpose |
| --- | --- |
| backend/app/finance/publication.py | New scoped transaction adapter, source locking, graph validation, atomic publication/receipt reconciliation and request wrapper |
| backend/app/finance/service.py | Add transactional record-creation wrapper and managed graph validation; delegate compatibility activation to persisted-receipt reconciliation. Step2 arithmetic and rate/recipient builders preserved |
| backend/app/finance/routes.py | Atomic receipt commands/cancellation, idempotent confirmation, canonical legacy references and unsafe-void safety hold |
| backend/app/orders/routes.py | Atomic financial finalization, post-commit artifacts, transactional archival and guarded commercial writes |
| backend/tests/test_commission_lifecycle.py | 45 focused lifecycle/API/failure/adapter cases |
| docs/audit/moneda-commission-step3-lifecycle-report.md | This report |

The existing Step2 service file was extended, not restored/replaced with HEAD. Twelve other pre-existing changed/untracked baseline files were hash-verified unchanged, including calculation.py, business_logic.py, both existing modified test files, the72-case Step2 test file, all prior commission documents and the unrelated quotation template. Thirteen existing shared service calculation/business definitions were AST-verified unchanged. Payout and credit-note handler definitions were also verified unchanged.

## Tests executed

All tests used MemoryStore or mocked driver/session objects. Dotenv loading and outbound sockets were disabled, production/provider environment configuration cleared, synthetic test secrets used, and temporary artifacts isolated. No persistent development/production database, migrations, data corrections, real email/OTP, VPS or deployed app was used.

| Run | Result |
| --- | --- |
| Initial focused lifecycle suite | 32 passed |
| Selected combined regression during development | 160 passed,1 failed,86 deselected: introduced orphan-cancellation source lookup incompatibility |
| Focused regression after compatibility fix | 42 passed (38 lifecycle +4 existing cancellation tests) |
| Selected combined calculation/lifecycle/regression suite | **170 passed,86 deselected** |
| Final focused calculation/lifecycle/legacy receipt/cancellation set | **123 passed** (45 lifecycle +72 Step2 +6 existing tests) |
| Final lifecycle rerun after error-detail/audit-context preservation | **45 passed** |
| Final Mongo session/primary-read contract checks | **2 passed** (subset of the45 lifecycle cases) |
| Static preservation/syntax/whitespace checks | Passed; final index empty and main retained |

The86 deselections in the selected combined suite include the15 pre-existing failures already reproduced against HEAD in Step2 plus unrelated API tests. They were not silently fixed or claimed as Step3 passes. See the Step2 report for exact names/baseline evidence. No unrelated full suite was rerun.

Coverage includes:

- Receipt-before-finalization and finalization-before-receipt, Advance full-collection and non-Advance partial collection.
- Repeated requests,20 concurrent finalization/confirmation calls, lost-success-response retry.
- Failure at OC, parent, second allocation, source-finalization and audit writes; rollback of data and counters; successful retry.
- Payment confirmation/activation rollback; invalid/rejected/zero/sub-cent/mismatched customer/source/currency receipts.
- Step2 calculation failure, additive recipient consistency and separate customer amount.
- Stored graph inconsistency/corrupt allocation rejection without history repair.
- Lower-role/anonymous API denials and direct-service Superadmin authority checks.
- /api and /api/v1 compatibility, source/final linking, final-only legacy sources and oc_id-only references.
- Stale edits, explicit unpaid cancellation/archival, cancellation failure rollback, prevention of cancelled reactivation and unsafe activated-receipt voiding.
- Mocked transaction-unsupported503 and explicit session propagation through all adapter operations.

Deferred: real Mongo replica-set rollback/unknown-commit/failover tests, multi-process contention against a real server, crash/restart tests, deployed topology verification, full consolidated regression/browser acceptance and production financial verification. Memory/thread tests and mock contracts do not prove those behaviors.

## Corrected current lifecycle

~~~mermaid
flowchart TD
    W["Persisted working Order"] --> G{"Existing source gate satisfied?"}
    G -->|Advance: invoice PAID| T["Begin transaction; lock source document"]
    G -->|Other terms: materials ready| T
    G -->|No| STOP["409; no financial publication"]
    T --> EXIST{"Existing complete publication?"}
    EXIST -->|Yes| SAME["Return original snapshot; no recalculation"]
    EXIST -->|Inconsistent or cancelled| REVIEW["409 review; preserve history"]
    EXIST -->|No| SNAP["Copy commercial snapshot; deterministic final OC ID"]
    SNAP --> CALC["Step2 engine once; independent employee / manager / customer"]
    CALC --> VALID["Verify complete allocation graph and internal total"]
    VALID --> RECEIPTS["Reconcile persisted confirmed receipts"]
    P["Receipt confirmation request"] --> PT["Transaction; same source lock"]
    PT --> VERIFIED["Verify receipt; update invoice; reconcile existing commission"]
    VERIFIED -->|Commission absent| WAIT["Commit receipt; finalization will replay it"]
    WAIT --> RECEIPTS
    RECEIPTS --> ACTIVE{"Qualifying confirmed receipt exists?"}
    ACTIVE -->|Yes| A["Parent and managed allocations ACTIVE; existing 30-day clock"]
    ACTIVE -->|No| PEND["PENDING PAYMENT; no fabricated activation"]
    A --> COMMIT["Commit OC, parent, children, source links and audit together"]
    PEND --> COMMIT
    VERIFIED -->|Commission present| PC["Commit receipt and activation together"]
    CALC -->|Any financial failure| ABORT["Abort transaction; retry same source"]
    VALID -->|Mismatch| ABORT
    COMMIT --> DOCS["After commit: derived documents / archive"]
    DOCS -->|Failure| WARN["Retain financial history; explicit document retry warning"]
    A --> VOID["Void/cancellation needing reversal"]
    VOID --> HOLD["409 safety hold; later adjustment workflow"]
~~~

The actual gate check happens inside the transaction after locking the source; the diagram's gate node represents the existing business prerequisite, not an unprotected precheck.

## Remaining risks and Steps4–6 dependencies

- Existing payout endpoint, settlement validation, recipient balances, ledger/report inconsistencies and credit-note/refund semantics are unchanged. Payout/credit-note commands are not covered by the new publication coordinator; their pre-existing concurrency/validation defects remain for later steps.
- No automatic repair/recalculation of historical incomplete sets. Explicit audited review/adjustments are still required.
- Local standalone Mongo cannot run these financial transactions; live configured topology remains unverified.
- Derived PDF/archive/email work is outside the financial transaction; durable delivery/retry/outbox behavior is not introduced. A post-commit process interruption can leave derived artifacts pending even though financial publication is complete.
- The transaction scope includes source links and numbering, not every unrelated application write. Stale commercial writes are guarded; generalized commercial editing/versioning redesign is not included.
- Receipt recording does not infer external bank-transfer uniqueness; settlement/provider duplicate-payment prevention remains deferred.
- New managed child activation is synchronized; legacy child statuses are not backfilled or converted into a recipient ledger.
- No new eligibility, maturity, rates/scopes, currency conversion, progressive slabs, UI, permissions, migrations, deployment or production verification.

**Stop after Step3. Step4 has not begun.**
