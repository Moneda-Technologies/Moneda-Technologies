# Moneda commission remediation - Batch 4A: startup repair safety

Date: 2026-12-01, Asia/Calcutta. Existing branch `main`, HEAD `1af03028b1c7784ac428cbc862b485cbb01e5f68`. Changes remain uncommitted; index empty.

## Scope and outcome

Fixed Batch 3 finding R1 in the receipt repair path only. The Batch 3 report was read and its startup sequence, repair/helper call graph, source and existing receipt tests were inspected. No legacy OC read compatibility fix, MongoDB readiness work, deployment change or broader startup rewrite was made. Batch 3 R7 remains reproducible and intentionally unfixed.

`repair_payment_states` now prepares a read-only plan for the entire receipt/rollup batch before any receipt, source-lock or financial write. A nonempty plan is rebuilt and validated inside the existing transaction boundary, then applied atomically. Validation errors propagate without writes; apply errors roll back the entire repair. Completed/no-op repairs cause no writes or duplicate repair audit entries on subsequent startup.

This is local MemoryStore/mocked-adapter verification. No live Mongo transaction/concurrency guarantee or production fix is claimed.

## Root cause and investigation

`app.__init__.create_app` calls `repair_payment_states(store)` once, after the existing store/index/bootstrap/schema/catalog/assignment setup and before quotation integrity and remaining service initialization. Searches found no other application caller; direct callers are tests. Receipt routes use `sync_order_payment_state` independently and retain their existing transaction/authorization behavior.

The old repair:

1. Listed up to 100,000 receipts.
2. Converted legacy PAID to CONFIRMED if confirmation actor/time were truthy, otherwise returned it to AWAITING SUPERADMIN CONFIRMATION.
3. Immediately persisted each status/submitted marker/repair audit entry.
4. Only then called `sync_order_payment_state` for every referenced order.

Strict invoice/receipt validation in the sync could throw after earlier receipt writes. Two Batch 3 examples were missing invoice currency and missing receipt currency on an apparently confirmed legacy row. Source rollups also wrote independent order, linked final OC and legacy quotation mirror updates. A later invalid order or storage error could therefore leave receipts AND earlier mirrors partly modified. There was no batch transaction or validation-before-mutation phase.

### Other startup dependencies and limits

- Store initialization creates indexes and has existing schema/index preparation; it does not call this receipt repair implicitly.
- `seed`/`ensure_business_logic_schema`, catalog synchronization and customer assignment repair run independently before it. These can alter configuration/catalog/hierarchy/assignment data, including existing incentive configuration/default policy setup. They were not modified.
- `repair_stale_conversions` runs afterward and independently updates quotation relationship/history/audit and archived order quotation links. It is not a receipt confirmation/commission repair and was not changed.
- Completed receipt repairs may remain committed if an unrelated later startup stage fails. This batch does not make all of `create_app` one transaction. It guarantees no partial **receipt-repair batch**, not global all-or-nothing startup or rollback of unrelated startup operations.
- Receipt repair does not create/recalculate incentives, allocations, commission ledger, settlements or reversals. Those collections and all unrelated startup functionality remain outside its write plan.

## Implementation and before/after behavior

### Read-only validation/preflight

Private `_StartupPaymentPlan` captures only the proposed updates made by the existing sync helper. Its reads project planned receipt status changes so rollups see the intended batch, while its update method never writes through to storage. No second rollup/calculation engine or full database clone was introduced.

`_preflight_payment_repair`:

- Traverses every receipt page in stable ID order, rather than silently stopping after 100,000 receipts.
- Resolves order_id/oc_id to the same canonical source; rejects missing, conflicting or orphan sources, inconsistent explicit final links and customer associations.
- Refuses automatic repair of legacy PAID on terminal sources and malformed audit history.
- Validates complete confirmation evidence before converting legacy PAID to CONFIRMED. Partial/invalid confirmation metadata requires review. Naive BSON UTC timestamps retain the existing `ensure_utc` validation contract; stored timestamps are not rewritten.
- Uses existing receipt/invoice policies for financial evidence; does not invent a total, currency, FX conversion, receipt amount or due date. Confirmed repairs require explicit EUR receipt evidence. An unconfirmed legacy row may keep its missing currency while returning to review; it is never included in confirmed received money and no currency is stored for it.
- Runs the existing `sync_order_payment_state` against the proposed batch to validate and plan all order/final-OC/legacy-quotation mirror writes before mutation.
- Rejects missing update targets, conflicting proposed mirror values and bounded relationship queries that would silently truncate the set. No invalid row is silently skipped and no partially valid subset is applied.

Existing strict invoice/currency exceptions remain visible; ambiguous repair/association/plan failures use `STARTUP_PAYMENT_REPAIR_REVIEW_REQUIRED`. There is no catch-and-continue, guessed historical currency or permissive fallback.

### Atomic apply and retry

The initial preflight is read-only. Empty/no-op plans return without requiring a mutation session or updating timestamps. If there are changes, the existing `publication.atomic` opens its existing transaction boundary and **rebuilds/revalidates the plan inside the transaction snapshot**. A stale outside preview is never trusted as authority for writes.

Only after full in-transaction validation does the apply phase acquire sorted canonical source locks and apply planned receipt and mirror patches. A missing write target raises rather than reporting success. Known pre-commit lock/write failures abort the batch through the existing atomic helper, including source lock metadata. An uncertain commit error remains a sanitized failure requiring review/retry of the same idempotent repair; it is not proof that no commit occurred. No partial financial graph or unsupported-topology sequential fallback is permitted.

Receipt monetary/exact values, currency, original payment/confirmation dates, references and prior audit entries remain untouched. Allowed repair changes retain the previous policy: canonical review/confirmed status, administrative submitted marker, one appended repair audit entry, and derived payment-state mirrors. No new payout, receipt approval, beneficiary or commercial policy was introduced.

Only changed fields are planned. A repeat sees canonical receipt statuses and already matching mirrors, producing no patch, source lock, timestamp change or additional audit. Concurrent MemoryStore retry tests commit one repair. Real Mongo multi-process behavior remains unverified; the existing session/source-lock design is reused without configuration changes.

## Exact files changed

1. `backend/app/finance/service.py` - private read-only repair planner, complete preflight, idempotent no-op and atomic revalidation/apply for `repair_payment_states`. Existing sync, rollup, receipt policy, calculation, publication, settlement and read API implementations are preserved.
2. `backend/tests/test_commission_remediation_batch4a.py` - new isolated startup repair regression tests.
3. `docs/audit/moneda-commission-remediation-batch4a-report.md` - this report.

No existing test assertion, app initializer, order/finance route, frontend, seed, migration, dependency, configuration or infrastructure file was changed in this batch. Existing shared-file work was extended, not replaced with HEAD.

## Tests and baseline comparison

All tests use the established offline harness: dotenv disabled, Mongo/provider environment cleared, synthetic test keys, socket connections denied, MemoryStore/TestConfig/mocks and Temp document directories. Full startup tests invoke bootstrap only on disposable in-memory fixtures. No existing persistent/shared database or migration was used.

### Focused coverage

- Late invalid invoice currency/total, receipt currency/amount, invalid/partial confirmation, orphan/mismatched source aliases/customer, terminal source, missing/wrong final, missing quotation and malformed audit history: writer spies plus full fixture equality prove zero real storage updates, including source locks.
- Valid review and confirmed repairs preserve every monetary/reference/history field and work on repeat without any writes.
- Read-only preflight includes receipt/order/final OC/legacy quotation patches without mutation.
- Apply failures at source lock, receipt, order, final OC and quotation: all fixture data rolls back; retry succeeds.
- Missing target during apply rolls back prior writes.
- Invalid record on page 2 (1,001 receipts) blocks the whole plan before writes; truncated final relationships and conflicting mirrors fail closed.
- Evidence changed after the outside preview is revalidated inside the transaction before any write.
- Concurrent startup retries commit one legacy repair/audit, in MemoryStore only.
- No-op read-only store needs no mutation session; mocked unsupported atomic storage fails without fallback.
- Actual `create_app` failure preserves synthetic financial records; two successful startups preserve completed financial repairs and initialize catalog/roles/services normally.

Initial focused-plus-receipt execution: 28 passed/1 known failure. Expanded execution before the last six boundary cases: 44 passed/2 known failures, covering startup, receipt state machine, receipt/OC deletion, order deletion and mocked Mongo startup tests. No new test/application failure was dismissed as baseline.

Final focused run: **35 passed in 2.62 seconds**.

Combined regression results and final preservation evidence are appended after the final run. Frontend/TypeScript/build and the full unrelated backend suite were not rerun for this service-only batch. No Mongo readiness or legacy OC acceptance is claimed.

### Baseline explicitly rechecked

The original 15 cases plus the known receipt-session failure and Batch 3 R7 were rerun: **17 failed, 106 deselected**, 10.66 seconds. All match their Batch 3 assertions:

| Case/group | Verified current outcome |
| --- | --- |
| Original 15 selected-suite failures | Same 401/status, retired-customer 403, first-send 422 and quotation-number expectation differences documented individually in Batch 3. |
| `test_normal_user_cannot_list_or_create_for_an_unassigned_customer` | Same initial allowed creation 401 vs 201. This is the existing receipt-session failure, not a new repair failure. |
| `test_confirmation_origin_contract_distinguishes_linked_and_historical` | Same null-data TypeError from the legacy OC listing conflict. Intentionally unfixed in Batch 4A. |

No failing baseline is counted as passing, and no auth permission was changed to make tests pass.

## Remaining risks and stop boundary

- Real Mongo commit/rollback/retry/concurrency is not tested in this batch. Nonempty repairs require the existing supported atomic transaction boundary and fail closed otherwise. No topology, deployment or readiness change was made.
- Full-batch preview/revalidation and one repair transaction may be costly for large histories. Transaction/relationship limits produce an explicit failure, not partial repair or silent truncation. No automatic batch splitting that would permit partial startup repairs was introduced.
- Invalid/ambiguous stored evidence still blocks startup receipt repair until separately reviewed with original evidence. No historical correction, currency normalization or persistent repair was executed.
- Startup outside this specific repair remains independently mutating as described above; no global startup atomicity is asserted.
- Batch 3 legacy OC compatibility R7, token-review UX, projection scale, baseline test debt and other release conditions remain outstanding. This is not release approval.

Work remains on existing `main`, with no commit, push, deployment, production/VPS access, persistent database mutation or migration. **Stop after Batch 4A.**


## Final validation on the final source

| Check | Result |
| --- | --- |
| New Batch 4A focused suite | **35 passed**, 2.62 seconds. |
| Combined relevant commission/startup/receipt/order regression | **679 passed, 1 failed, 86 deselected**, 179.08 seconds. The sole failure is the previously verified receipt-session 401 vs 201 case, not a new failure. |
| Explicit baseline preservation | **17 failed, 106 deselected**, 10.66 seconds; original 15 plus receipt-session failure and intentionally untouched Batch 3 legacy OC regression. Every assertion matches Batch 3. |
| Python syntax | Changed service and new test file parse successfully. |
| Diff/whitespace | `git diff --check` and new test/report whitespace checks passed. Git LF/CRLF notices are normalization notices, not test failures. |
| Frontend/full unrelated backend/live Mongo | Not run in Batch 4A; no claims of new frontend, production, release or real Mongo transaction acceptance. |

The combined selection retains the prior Batch 2 commission/finance regression selection (with the same original 15 baseline exclusions and unrelated API deselections), adds `test_commission_remediation_batch4a.py`, `test_payment_state_machine.py` and `test_mongo_startup.py`, and deliberately leaves the known receipt-session failure visible. It covers calculation, publication/lifecycle, ledger/reconciliation, settlements/reversals, workspace scoping, Batches 1-2, Superadmin account policy, business structure, pricing, customer profile, receipt/OC deletion, order deletion and relevant API cases. The 86 deselections are not passing checks. The 35 focused passes are included in the combined result, not extra distinct tests added to its count.

All backend invocations use the offline Python prelude documented in the Batch 3 report. The focused invocation is `pytest.main(['backend/tests/test_commission_remediation_batch4a.py','-q','--tb=short','--show-capture=no','-p','no:cacheprovider'])`. The baseline command targets API/business/order/receipt/production-cleanup test files with `-k` selecting the original 15 names plus the two explicitly listed cases above. No test assertion or permission was changed to hide those failures.

## Final preservation and safety evidence

The pre-Batch-4A manifest covered **338 existing versionable files**. All remain present. Only `backend/app/finance/service.py` changed; the other **337 are byte-identical**, including every existing test, all prior commission implementations/reports, initializer/startup dependencies, routes, frontend and unrelated quotation-template work. Exactly two new paths were added: the Batch 4A focused test and this report. The service edit is limited to the startup repair function and its private planner/preflight helpers; existing financial calculation/rollup/read/command behavior elsewhere was preserved.

Final branch remains **main**; HEAD remains **1af03028b1c7784ac428cbc862b485cbb01e5f68**; Git index remains **empty**. All earlier tracked/untracked work is retained. No branch switch/creation, reset, clean, stash, overwrite/revert of unrelated work, staging, commit or push occurred.

No deployment, production/VPS access, persistent MongoDB change, shared-database connection, migration against an existing database, provider message or historical data correction was performed. Test bootstrap and failure injection touched disposable MemoryStore fixtures only. **Batch 4A complete; stopped without addressing legacy OC compatibility or MongoDB release readiness.**
