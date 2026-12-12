# Moneda commission Batch 3 - release validation

Date: 2026-12-01 (Asia/Calcutta). Checkout: `W:\Moneda Calculator`; existing `main`, HEAD `1af03028b1c7784ac428cbc862b485cbb01e5f68`.

## A. Executive verdict

**NOT READY FOR RELEASE**

This is validation and reporting only. No application, test, configuration, infrastructure or historical record was fixed. The eight requested reports were cross-checked with the current implementation; earlier reports describe their own historical phase, not the final combined behavior.

The local core has strong exact-calculation, source-lock, transaction-adapter, immutable-ledger, recipient-scoping and settlement controls. Batch 1 and Batch 2 corrections remain present. Release acceptance is blocked by the absence of real Mongo transaction/concurrency evidence, a newly reproduced startup repair integration defect, and a legacy OC read regression. The full backend produced **1,131 passed / 43 failed**; untouched HEAD produced **646 passed / 42 failed**. All 42 shared failures match their original assertions; the additional failure is independently reproduced below. UI confirmation/token binding and projection scale limitations also remain open.

No production topology, backup, restore, live login, payout or deployed correctness is certified by this report.

## B. MongoDB requirements and environment evidence

### Required capability

The financial graph requires a transaction-capable **replica set or sharded cluster**, not a standalone server: sessions, multi-document snapshot transactions, primary reads, majority-acknowledged commits, document write-conflict detection and unique constraints. MongoDB's documented minimum FCV is 4.0 for replica-set transactions and 4.2 for sharded transactions. These historical feature floors are not a recommendation to deploy obsolete server versions. [MongoDB production considerations](https://www.mongodb.com/docs/manual/core/transactions-production-consideration/).

The installed PyMongo is **4.15.1**, with local driver constants `MIN_SUPPORTED_SERVER_VERSION=4.2` and `MIN_SUPPORTED_WIRE_VERSION=8`; requirements allow `pymongo>=4.14.1,<5`. The tested driver therefore requires at least server 4.2 even though replica-set transactions originated earlier. Use a supported compatible server/driver release and verify FCV, transaction privileges, majority availability and collection/index provisioning in the approved target. No target URI or environment value was inspected to infer production topology.

`docker-compose.yml` declares `mongo:7` with a named persistent volume and ping healthcheck, without `--replSet` or initiation. That definition alone is standalone and insufficient. It does not establish where the real backend connects; production configuration was intentionally not accessed.

### Local disposable environment availability

Read-only checks:

```powershell
Get-Command docker,mongod,mongosh -ErrorAction SilentlyContinue | Select-Object Name,Source
docker context show
docker context inspect --format '{{.Endpoints.docker.Host}}'
docker --context desktop-linux info --format '{{.ServerVersion}}'
```

Only the Docker CLI was found. Its selected context uses the local Docker Desktop named pipe. The daemon query failed because that named pipe does not exist. `mongod` and `mongosh` were not installed on PATH. No safe running disposable replica set was available through those tools. Docker Desktop/services were not started, nothing was installed, no existing container/volume was changed and no configured database was probed.

**All real MongoDB scenarios are NOT RUN.** No temporary Mongo database/container was created; therefore no database/container cleanup was necessary. Temporary source/test/build/browser artifacts are retained outside the worktree and contain synthetic evidence only.

### Startup versus command failure

`MongoStore._connect_and_initialize` creates a client with retryReads/retryWrites, bounded connection/selection/socket timeouts and the default datetime codec. It pings and initializes indexes. `MongoStore.health` checks ping/collections/index readiness; neither it nor application startup verifies session/transaction topology with a transaction. A standalone can therefore appear healthy and start before financial commands fail.

`publication.atomic` opens `client.start_session()` as a context manager and invokes `session.with_transaction` with snapshot read concern, majority write concern and PRIMARY preference. Mongo errors become sanitized 503 `COMMISSION_TRANSACTION_FAILED`; there is no sequential financial-write fallback and no success response after that error. Unsupported transaction commands may be rejected at the first transactional operation, not by an explicit startup preflight. The mock unsupported-topology test proves no fallback callback was invoked, not real-server rollback.

Startup also performs existing index/schema/catalog/assignment/conversion synchronization. In particular it unconditionally calls `repair_payment_states` outside the new financial transaction boundary. This means the whole application's startup cannot be described as read-only or universally fail-before-write; see finding R1.

## C. Actual execution paths and atomicity coverage

| Path | Current implementation and boundary |
| --- | --- |
| Calculation/snapshots | `calculation.py` exact Decimal fixed percentages, EUR bases, HALF_UP and approved sign-safe legacy residual/rejection. `service.create_incentive_for_order` is transaction-decorated and reuses committed snapshots. Creator, manager and customer buckets stay separate. No new rate policy was inferred. |
| OC publication | `orders.finalize_order` -> `publish_final`: fresh stored Superadmin, persisted source checks, source revision write, deterministic final/source operation IDs, counter, OC, parent, allocations, ledger, activation, source/quote links and audit in one transaction. Existing publication is validated, never re-rated or repaired. |
| Receipt confirmation | `confirm_payment` -> `confirm_receipt`: fresh Superadmin, same source lock, live source and strict EUR evidence, receipt state, rollup, activation and audit in one transaction. Advance still needs full authoritative EUR invoice payment; non-Advance positive partial activation remains supported. |
| Ledger | `append_accruals` requires `TransactionStore`, the ledger version and the matching publishing graph. Deterministic accrual IDs, exact snapshot references and validation prevent silent duplication/backfill. No external bank/provider call. |
| Availability/approval | `settlements.project` is a snapshot read. Employee/manager settlement needs verified positive receipt and the existing 30-day due date, intact source/snapshot identity and no review reasons. `approve` rereads Superadmin, rejects self-approval, locks sources, validates token/balance and appends reservations/workflow/audit atomically. |
| Payment/partial payment | `finish` uses the stored approved amount/allocations; strict payloads reject client replacement amounts. Source locks, eligibility, payment-reference uniqueness, reservation release, cash debit, workflow completion and audit share the transaction. Partial approvals preserve exact remaining amounts. |
| Reversal/recovery | `reverse` is Superadmin-only, source-linked, token/idempotency guarded and capped by unreversed entitlement. Reversal, movement, audit and any separate recovery obligation commit together. No payroll deduction, write-off, external transfer or reassignment. |
| Archive | Transactional order/incentive handlers and the direct cancellation service use `require_reversed`. Verified empty publications and explicit zero accruals are allowed; missing/unreconciled/outstanding facts are blocked. Soft history remains; OC retry retains existing 404 and incentive retry 200, with no repeated financial cancellation. |
| Legacy APIs | Both prefixes retain Batch 1 allowlisted/recipient-scoped DTOs. Batch 2 uses non-mutating date-normalized legacy reads. Compatibility activation is inside `atomic_request` and reuses persisted receipt evidence. Parent-only payout and managed parent-only credit-note bypasses remain blocked. |
| Customer-only correction | Verified frozen customer-bearer liability can be reversed by existing Superadmin policy; customer settlement stays blocked by missing verified beneficiary/approved eligibility. Ambiguous preexisting PAID history is not cleared or repaired. |

All tested modern command DB calls use the session-bearing adapter. `ContextVar` routing is reset in `finally`; nested calls passed a TransactionStore join the existing transaction. Mongo sessions are operation-local and close on exit. MemoryStore uses a global RLock plus deep-copy rollback of data/counters; this is an isolated test model, not cross-worker Mongo proof.

Mandatory uniqueness includes Mongo `_id`, source_order_id for final OCs, order_id for parents and allocation_key for allocations. Movement/reversal/settlement/reference identities are deterministic `_id`s. Actual concurrent uniqueness/index behavior has not been verified against Mongo.

### Callback retry and post-commit side effects

Callbacks perform DB-only calculations/writes/audit and do not email, generate PDFs or call WorkDrive. The OC signature is read before the transaction. PDF/version/archive work occurs after successful financial commit; errors retain financial state and return a document warning. Receipt notification/email-log work also occurs after commit, and a repeated confirmed receipt skips resending.

PyMongo may rerun a callback for a transient transaction error, or retry commit for an unknown commit result. The installed driver algorithm was inspected and exercised with simulated session methods; it is not equivalent to server fault injection. [PyMongo transaction callback/retry documentation](https://www.mongodb.com/docs/languages/python/pymongo-driver/current/crud/transactions/).

Application retries are distinct: same source/payment reference or the same actor/key/payload returns committed financial facts; key reuse with changed facts conflicts. Fresh changed keys still face authoritative balances, workflow state and reference uniqueness. After an uncertain 503, callers must retry/review the same operation, not assume it rolled back.

Post-commit artifacts/notifications do not have transactional exactly-once delivery. A lost HTTP response can leave an existing financial commit without later derived work, and returning an already-published record does not itself replay OC document generation. Their recovery is an operational concern, not a reason to erase or republish financial history.

## D. Failure injection and scenario evidence

Every row below has **real MongoDB: NOT RUN**. Evidence is deliberately classified at its actual level.

| Scenario | Local evidence level/result |
| --- | --- |
| Complete publication graph commits | Existing lifecycle/ledger tests, MemoryStore only. |
| OC/parent/second allocation/source/audit/ledger failure aborts graph and counters | Existing injected MemoryStore failures; successful later retry covered. No real server before-commit fault tested. |
| Committed publication/lost response reuses snapshot | Existing application retry tests, MemoryStore; rate change cannot re-rate committed history. |
| Concurrent publication and receipt confirmation | Existing thread tests, MemoryStore RLock only. Mongo write conflicts/constraints not verified. |
| Concurrent approval/payment/reversal | Existing thread tests prevent double reservation/debit and reject stale competing actions, MemoryStore only. |
| Partial settlement and exact remainder | Existing settlement/report tests, MemoryStore exact strings; no external transfer. |
| Settlement/reversal mid-write failure | Existing injected movement failure tests verify unchanged financial facts in MemoryStore. |
| Duplicate keys/references | Existing duplicate-reference/idempotency tests plus simulated driver DuplicateKeyError mapping. Actual database race/unique constraint not tested. |
| Transient transaction error | Actual installed `ClientSession.with_transaction` algorithm with fake session: callback twice, abort once, commit once. No real storage rollback. |
| Unknown commit result | Same algorithm/fake session: callback once, commit called twice. No network/primary/failover experiment. |
| Callback exception/cleanup | Fake session RuntimeError: one callback, one abort, no commit; exception propagated. Context reset and session exit checked. |
| Failure returned to caller | DuplicateKeyError probe produced sanitized 503 with no success/fallback. Generic callback error propagated rather than becoming success. |
| Commit completed before response is lost | MemoryStore post-command replay probes for approval, payment and reversal returned identical records; one settlement, one cash debit and one reversal. This is application replay evidence, not uncertain Mongo commit evidence. |
| Customer-only reversal | Batch 2 tests: all legacy reads before/after reversal are non-mutating; payout remains blocked; duplicate/unauthorized/excess actions tested; employee/manager balances preserved. |
| Zero/unknown/nonzero archive and retries | Batch 2 and lifecycle tests validate allowed zero, denied unknown/nonzero, preserved snapshots/ledger/audit and existing retry responses. |

The four simulated driver branches all checked session close and restoration of the transaction ContextVar. They did not create a Mongo client connection or assert a server committed anything. No failover, primary stepdown, multi-process race, actual commit acknowledgement loss or durable restore was tested.

## E. Historical review-only inventory

This inventory describes **conditions**, not production record counts. No live or persistent historical records were queried.

| Condition requiring review | Current protection / decision required |
| --- | --- |
| Numeric-only/unversioned snapshots or allocations | Unknown precision is reported literally, not promoted into exact ledger authority. Approved original source evidence and a separate correction/backfill policy are required. |
| Missing/colliding source, final OC, product line, recipient, publication or allocation reference | Validation/quarantine blocks new spending/correction; no automatic source fabrication. Establish the exact original graph. |
| Missing/extra/duplicate ledger/workflow/audit/payment-reference records | Reconciliation reports discrepancies and quarantines availability. Investigate the actual facts; do not treat a projected zero as proof of no liability. |
| Legacy PAID customer-only parent | Unrepresented legacy financial activity blocks reversal/settlement. Internal gross zero cannot prove absence of customer cash payment. Review payment, payout, credit/adjustment history before any separately authorized correction. |
| Valid frozen customer-only liability | Reversal can cancel that exact economic bucket; it does not establish a beneficiary or payout eligibility. Verified beneficiary mapping and approved customer payout policy remain absent. |
| Missing/invalid due/confirmation dates or unlabelled/foreign currency | Batch 2 reads expose date review/nulls and preserve stored status; strict new receipt/publication paths refuse guessed currency/FX. Do not invent a due date, rate or receipt conversion. |
| Paid/deducted/payout-linked legacy activity or credit adjustments | No automatic conversion into recipient cash/reversal facts. Require attributable original evidence. |
| Recovery obligation after reversing paid entitlement | Remains a separate claim; no automatic offset, payroll deduction, collection or discharge policy. |
| Empty or zero managed publication | Zero must be proven through exact snapshots, complete allocation/ledger sets, source identity and no conflicting legacy activity. Missing evidence remains blocked. |

Scoped reads and reconciliation preserve history. However, the legacy startup repair still changes historical receipt state automatically, independently of the read-only APIs. That gap prevents a blanket claim that every application entrypoint merely reports historical ambiguity.

## F. Outstanding risks and smallest future remediation

### R1 - HIGH: startup repair can partially mutate receipt history then abort startup

Affected path: `app.__init__.create_app:152` -> `finance.service.repair_payment_states:361` -> `sync_order_payment_state:204` -> strict invoice/receipt policy. Startup runs this on the base store, outside `atomic`, without a source lock. It updates all legacy PAID rows before attempting order rollups.

Two offline synthetic probes reproduced:

1. A working POD order with an amount but missing currency and a legacy PAID receipt: repair changes receipt to AWAITING SUPERADMIN CONFIRMATION and appends repair audit, then throws `INVOICE_CURRENCY_REVIEW_REQUIRED`.
2. An explicitly EUR order with a legacy PAID receipt carrying confirmation actor/time but no receipt currency: repair changes receipt to CONFIRMED and appends repair audit, then throws `RECEIPT_CURRENCY_OR_AMOUNT_INVALID`.

In both, state differs after the exception. `create_app` does not catch that failure at this call. The same minimal fixtures against untouched HEAD return normally; this confirms an integration regression from stricter policy reused by legacy startup repair, rather than one of the 15 known test failures. The underlying automatic startup mutation predates remediation; its new strict-policy abort is distinct.

This was reproduced only in MemoryStore; no actual historical database was changed. On a real base store the writes are independent Mongo operations, so they do not share rollback with the later error. Exact production prevalence is unknown.

Smallest future task: define a non-mutating startup review policy for unsupported historical evidence, and isolate any separately approved repair command with preview, source locking, atomicity and failure tests. Do not silently assign currencies, re-confirm receipts, clear PAID, relax the new validators or fix production data as part of a code patch. No fix was implemented here.

### R2 - HIGH acceptance gate: no real Mongo transaction validation

No standalone-to-replica conversion, real rollback/race/failover test or target topology verification was authorized/performed. Ping/index health is not transaction readiness. A separately approved disposable environment and then approved staging acceptance must establish the scenario matrix before release. No implementation change was made.

### R7 - HIGH: strict command rollup makes legacy OC reads fail

The newly failing `backend/tests/test_production_cleanup.py::test_confirmation_origin_contract_distinguishes_linked_and_historical` passes on untouched HEAD but fails in the active worktree. `orders.routes.list_order_confirmations` -> `_enrich_order_rows:590` -> `service.payment_rollup` -> `receipt_policy.invoice_eur` now requires an invoice grand total even for an old OC being read with no receipt. The shared policy raises 409 `INVOICE_CURRENCY_REVIEW_REQUIRED`; the test's subsequent access to null data raises TypeError. That TypeError is an assertion symptom, not the actual backend cause.

Independent isolated HTTP reproduction: insert a synthetic historical order containing only ID, OC number, customer reference and Pending status. With a valid synthetic Superadmin/customer context, GET `/api/v1/order-confirmations?limit=100` and GET `/api/v1/orders/<synthetic-id>` both return 409 and null data in the active worktree, but both return 200 on untouched HEAD. The orders remain unchanged. A single unknown record can therefore block the entire requested list page instead of being displayed with an explicit unknown/review balance.

Smallest future task: distinguish non-mutating historical presentation from strict receipt/finalization currency decisions. Unknown read amounts should remain explicitly unknown/review-required, without inventing zero, EUR conversion or a valid payable balance. Keep strict confirmation/publication enforcement and recipient scope intact. Add list/detail regression coverage. No fix or historical data repair was made here.

### R3 - full-suite failures

Exact results and reference comparison appear below. The 15-case historical baseline was a selected-suite baseline, not a claim that the entire backend was green. Additional full-suite failures must be triaged individually; they cannot be dismissed because the commission subset passes.

### R4 - MEDIUM: UI confirmation is not bound to the refreshed financial snapshot

The existing action handler fetches a fresh balance/state token after the operator's confirmation and submits immediately, without re-rendering changed facts and obtaining renewed review. Backend caps/authority remain in force; this is not a demonstrated double-spend bypass. Smallest future task: display the fresh snapshot and require renewed confirmation when relevant facts change, retaining stale-token checks/idempotency.

### R5 - MEDIUM: global projections, quarantine and transaction duration

Full-history scans/joins precede scoped filtering/pagination and are used by tokens and commands. One corrupt movement globally quarantines availability. Representative load, query plans/indexes, transaction lifetime and operational policy remain unverified. Do not introduce a second mutable balance authority to mask this. Benchmark/design under separate scope.

### R6 - MEDIUM/LOW: delivery and unrelated release debt

Post-commit document/email recovery lacks exactly-once delivery; define monitored retry/review without republishing money. Main build retains the >500 kB chunk warning. The unrelated pre-existing `display: fl+ex` quotation-template change remains untouched and needs separate review/exclusion. Historical beneficiary/FX/recovery decisions remain outstanding. None was fixed in this validation batch.

## G. Deployment prerequisites - not performed

- Resolve R1 and R7, and explicitly triage the 42 reproducible baseline failures before release approval.
- Establish an approved transaction-capable target identity and topology/FCV, supported driver/server pairing, session privileges, primary/majority availability, required collections and unique indexes. Verify real isolated rollback/concurrency/commit-uncertainty tests before staging acceptance.
- Verify consistent recoverable backups of database and document/upload dependencies, with evidence from an isolated restore. **No backup/restore readiness was checked or certified here.** Do not infer recoverability from service health or collection counts.
- Review backend-only secrets, stable authentication/encryption keys, TLS/allowed origins, provider configuration and test/demo isolation through a separately authorized process. No credentials/configured URI values were printed or rotated.
- Review existing startup data synchronization before connecting a new version to historical data. AUTO_SEED=false does not disable every schema/catalog/payment/conversion repair.
- Monitor transaction failure/error codes, stale conflicts, reconciliation/recovery backlog, unknown legacy evidence, post-commit document/email failures, latency and snapshot transaction duration. Validate operational indexes/load and alerting in staging.
- Run real authenticated browser-to-Flask-to-Mongo flows for relevant roles, receipts, partial settlements, reversal and archive. Synthetic browser fixtures do not prove that integration.
- Coordinate release authorization: `.github/workflows/deploy.yml` deploys on a push to main. No commit/push/manual deployment was performed or authorized by this batch.

## H. Files and safety

The only intended versionable addition is **this report**, `docs/audit/moneda-commission-batch3-release-validation-report.md`. No application/test/configuration/dependency changes or fixes were made.

Before validation: existing main/HEAD recorded above; Git index empty; all dirty/untracked paths inventoried; 337 existing versionable files hashed. The untouched reference was extracted using `git archive HEAD` into a new Temp directory. It is not another branch or a checkout operation and never replaced the active workspace. No configured database, .env contents, personal data or real credentials were copied into terminal/report output.

No production database access, persistent database change, migration, commit, push, deployment or VPS access occurred. Synthetic startup repair demonstrations and test bootstrap modify only disposable in-memory fixtures. No persistent Mongo database/container was created. Prior uncommitted work preservation is checked again below.

**Stop after this validation report. No Batch 4, repair, deployment or unrelated improvement was started.**

## I. Commands and completed results

The final test counts, full failure inventory/reference comparison, exact test harness/commands and final Git/hash evidence follow below.

### Reproducible isolation harness

Python input was sent through PowerShell here-strings to `python -`. Every backend invocation used this exact safety prelude before importing/running pytest:

```python
import os, sys, tempfile, socket, dotenv
dotenv.load_dotenv=lambda *a,**k:False
for key in list(os.environ):
 if key.startswith(('ZOHO_','MAIL_','MONGODB_','SUPERADMIN_','IP_GEO_','GPS_','EXCHANGE_RATE_','FLASK_')) or key in {'SECRET_KEY','INTEGRATION_ENCRYPTION_KEY','RATELIMIT_STORAGE_URI','DEMO_MODE','AUTO_SEED','DEV_AUTH_BYPASS'}: os.environ.pop(key,None)
os.environ.update(SECRET_KEY='isolated-test-only',INTEGRATION_ENCRYPTION_KEY='isolated-test-only',MONGODB_URI='',RATELIMIT_STORAGE_URI='memory://',AUTO_SEED='false',DEMO_MODE='false')
sys.path.insert(0,os.path.abspath('backend'))
from app.config import Config,TestConfig
from pathlib import Path
folder=Path(tempfile.mkdtemp(prefix='moneda-commission-step2-'))
for config in (Config,TestConfig):
 config.PDF_DIRECTORY=folder/'pdf'
 config.UPLOAD_DIRECTORY=folder/'uploads'
def denied(*a,**k): raise RuntimeError('Outbound network disabled during isolated tests')
socket.socket.connect=denied
socket.create_connection=denied
import pytest
```

The synthetic test-key literals above are not real credentials. Dotenv loading is disabled, Mongo configuration is blank, socket connects are denied and PDF/upload directories are redirected to Temp. Tests that mock Mongo/provider APIs still exercise those mocks; none can reach a real server through this harness.

Full backend command, from the active worktree (same prelude above):

```python
raise SystemExit(pytest.main([
    'backend/tests', '-q', '--tb=short', '--show-capture=no',
    '-p', 'no:cacheprovider']))
```

Separate focused command with the same prelude:

```python
raise SystemExit(pytest.main([
    'backend/tests/test_commission_calculation.py',
    'backend/tests/test_commission_lifecycle.py',
    'backend/tests/test_commission_ledger.py',
    'backend/tests/test_commission_settlements.py',
    'backend/tests/test_commission_workspace.py',
    'backend/tests/test_commission_remediation_batch1.py',
    'backend/tests/test_commission_remediation_batch2.py',
    '-q', '--tb=short', '--show-capture=no', '-p', 'no:cacheprovider']))
```

**Focused result: 486 passed in 177.50 seconds.** The suite includes 72 calculation, 45 lifecycle, 51 ledger, 68 settlement, 16 workspace, 83 Batch 1 and 151 Batch 2 checks. These are a subset of the full backend run, not additional distinct tests to add to its total.

Untouched reference extraction, executed from the existing main worktree:

```powershell
$batch3Reference = Join-Path $env:TEMP ('moneda-batch3-reference-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $batch3Reference | Out-Null
$batch3Archive = Join-Path $batch3Reference 'head.zip'
git archive --format=zip --output=$batch3Archive HEAD
Expand-Archive -LiteralPath $batch3Archive -DestinationPath (Join-Path $batch3Reference 'head')
Write-Output $batch3Reference
```

Reference location: `C:\Users\athul\AppData\Local\Temp\moneda-batch3-reference-a727b4d3dd1447f38280d403dd855798\head`. The full backend command was run there with the same prelude and a pytest reporting hook that saved synthetic failure node IDs/tracebacks to `batch3-baseline-results.json` inside that Temp copy. It did not read a configured database, replace active files or use another branch.

Frontend commands, each from `frontend`:

```powershell
node --test tests/*.test.mjs
node node_modules/typescript/bin/tsc --noEmit
$batch3Build = Join-Path $env:TEMP ('moneda-batch3-build-' + [guid]::NewGuid().ToString('N'))
node node_modules/vite/bin/vite.js build --outDir $batch3Build
node tests/commission-browser.mjs
```

| Frontend check | Current result |
| --- | --- |
| All discovered `*.test.mjs` unit/regression tests | **33 passed**, 0 failed/skipped. Includes commission exact formatting, device access and mandatory login GPS tests. |
| TypeScript strict/no-unused check | Exit 0; independently rerun and passed. |
| Production Vite build | Exit 0; 1,606 modules. Main chunk 550.29 kB / 143.86 kB gzip; existing >500 kB warning. |
| Build artifact | `C:\Users\athul\AppData\Local\Temp\moneda-batch3-build-8298e86a8c9848dfb059b0d897721413`. Existing repository dist was preserved. |
| Commission Chromium fixture | **27 responsive/action checks passed**; artifact folder `C:\Users\athul\AppData\Local\Temp\moneda-commission-ui-dl0QgI`. Synthetic API interception, not live Flask/Mongo acceptance. |

The separate device-workspace browser script was not run: this commission gate ran all frontend unit tests and the commission browser fixture, not every unrelated browser acceptance script. No deployed Chrome or production site was opened.

### Final full-backend and reference results

| Run | Actual result |
| --- | --- |
| Entire active backend suite | **1,131 passed, 43 failed**, 719.36 seconds; no skipped/deselected cases. |
| Entire untouched HEAD backend suite | **646 passed, 42 failed**, 535.21 seconds; no skipped/deselected cases. |
| Original 15-case baseline | All 15 failed at the same assertions/status differences in both full runs and match the prior documented baseline. None is fixed or counted as passing. |
| Other shared failures | **27 additional failures** reproduced on HEAD with the same assertions as the current worktree. They were outside the earlier selected-suite baseline. |
| New full-suite regression | **1**, the historical OC origin/read contract described in R7. HEAD passes it; isolated current/HEAD HTTP probes confirm 409 versus 200. |
| Separate new integration probe | R1 startup partial mutation/strict-policy abort reproduced with two minimal MemoryStore fixtures; HEAD returns normally for both. This is not covered by the current failing test set and is not a baseline exception. |

All 42 common failures were compared by node ID, assertion location and primary error/actual-versus-expected values. Random synthetic archive UUIDs were normalized solely for comparison; neither their failure nor the empty archive list was dismissed. There are no missing common failures or failures reclassified merely by status similarity. The current run adds the 486 new commission cases, all passing, to HEAD's 688 cases; one of those shared 688 regresses (R7), giving 1,174 current cases.

The report does not label 42 baseline failures as acceptable release behavior. They span stale synthetic session/authorization fixtures, retired customer/catalog expectations, quotation numbering/sending, revision archive behavior, CRM and profile/invitation contracts. Separate owners must triage actual product defects versus obsolete fixtures without weakening permissions or rewriting financial history.

### Every failed test and classification

The paths below are relative to `backend/tests`. All rows labelled baseline reproduce at the same assertion on untouched HEAD. This is the complete 43-case active failure inventory.

| Test | Classification | Current failure |
| --- | --- | --- |
| `test_api.py::test_customer_creation_assigns_creator_and_me_uses_canonical_access` | Additional HEAD baseline | assert 401 == 201 |
| `test_api.py::test_admin_customer_assignment_is_server_enforced_and_idempotent` | Additional HEAD baseline | assert 401 == 403 |
| `test_api.py::test_customer_access_migration_promotes_explicit_legacy_user_relationship` | Additional HEAD baseline | assert 401 == 200 |
| `test_api.py::test_quotation_sequence_and_snapshot_immutability` | Original 15 | AssertionError: assert 'MT-MONEDA-001' == 'MT-MONEDA-DEMO-001' |
| `test_api.py::test_sent_quotation_can_be_resent_without_duplication_and_logs_event` | Original 15 | assert 422 == 200 |
| `test_api.py::test_customer_specific_quotation_sequences_are_independent` | Original 15 | AssertionError: assert 403 == 200 |
| `test_api.py::test_customer_carts_are_isolated_and_persistent` | Additional HEAD baseline | AssertionError: assert 403 == 200 |
| `test_api.py::test_customer_code_is_stable_when_customer_name_changes` | Additional HEAD baseline | TypeError: 'NoneType' object is not subscriptable |
| `test_api.py::test_india_price_preview_ignores_legacy_gst_flags` | Additional HEAD baseline | AssertionError: assert 403 == 200 |
| `test_api.py::test_price_preview_quantity_ten_keeps_explicit_zero_discount` | Additional HEAD baseline | AssertionError: assert 403 == 200 |
| `test_api.py::test_price_preview_discount_options_are_authoritative[0]` | Additional HEAD baseline | assert 404 == 200 |
| `test_api.py::test_price_preview_discount_options_are_authoritative[0.5]` | Additional HEAD baseline | assert 404 == 200 |
| `test_api.py::test_price_preview_discount_options_are_authoritative[1]` | Additional HEAD baseline | assert 404 == 200 |
| `test_api.py::test_price_preview_discount_options_are_authoritative[2.5]` | Additional HEAD baseline | assert 404 == 200 |
| `test_api.py::test_order_update_is_noop_for_duplicate_payload_and_archives_each_revision_once` | Additional HEAD baseline | Expected archived version list; observed empty list |
| `test_api.py::test_superadmin_price_lists_use_real_server_assets_and_audit_delivery` | Additional HEAD baseline | assert 403 == 200 |
| `test_api.py::test_user_can_convert_own_authorized_quotation` | Original 15 | assert 401 == 200 |
| `test_api.py::test_user_cannot_convert_another_users_quotation_outside_scope` | Original 15 | assert 401 == 403 |
| `test_api.py::test_oc_owner_can_view_and_record_payment_and_incentive_but_not_confirm` | Original 15 | AssertionError: assert 401 == 200 |
| `test_api.py::test_authorized_admin_can_view_and_record_payment_but_not_confirm` | Original 15 | AssertionError: assert 401 == 200 |
| `test_api.py::test_order_confirmation_configuration_is_server_authoritative` | Original 15 | assert 403 == 201 |
| `test_api.py::test_order_confirmation_rejects_more_than_five_additional_recipients` | Original 15 | assert 403 == 422 |
| `test_api.py::test_order_confirmation_rejects_invalid_additional_recipient` | Original 15 | assert 403 == 422 |
| `test_api.py::test_non_superadmin_cannot_confirm_payment` | Original 15 | assert 401 == 403 |
| `test_api.py::test_category_incentive_configuration_is_superadmin_only` | Original 15 | assert 401 == 200 |
| `test_api.py::test_india_inr_display_creates_eur_tax_free_quotation` | Original 15 | AssertionError: assert 403 == 200 |
| `test_api.py::test_magnum_price_preview_uses_seeded_eur_price_and_exact_area` | Additional HEAD baseline | assert 404 == 200 |
| `test_business_restructure.py::test_user_cannot_read_or_modify_incentive_configuration` | Original 15 | AssertionError: assert 401 == 403 |
| `test_crm_company_wide.py::test_crm_is_company_wide_without_selected_customer_and_resolves_identity` | Additional HEAD baseline | assert None |
| `test_crm_company_wide.py::test_crm_customer_filter_and_lead_creation_do_not_require_header_context` | Additional HEAD baseline | assert 403 == 200 |
| `test_crm_company_wide.py::test_crm_ignores_header_customer_by_default` | Additional HEAD baseline | AssertionError: assert 403 == 200 |
| `test_crm_company_wide.py::test_crm_reminders_ignore_header_customer_by_default` | Additional HEAD baseline | AssertionError: assert 403 == 200 |
| `test_email_change.py::test_email_change_requires_allowed_domain_and_verification` | Additional HEAD baseline | AssertionError: assert 403 == 422 |
| `test_email_change.py::test_email_change_resend_and_cancel_preserve_current_email` | Additional HEAD baseline | AssertionError: assert 403 == 200 |
| `test_email_change.py::test_email_change_rejects_duplicate_email` | Additional HEAD baseline | assert 403 == 409 |
| `test_order_deletion.py::test_superadmin_can_delete_oc_and_lower_roles_remain_denied` | Original 15 | assert 401 == 200 |
| `test_payment_state_machine.py::test_normal_user_cannot_list_or_create_for_an_unassigned_customer` | Additional HEAD baseline | assert 401 == 201 |
| `test_production_cleanup.py::test_roles_endpoints_are_explicitly_superadmin_only` | Additional HEAD baseline | AssertionError: assert 401 == 403 |
| `test_production_cleanup.py::test_user_role_options_do_not_expose_permissions` | Additional HEAD baseline | assert 401 == 200 |
| `test_production_cleanup.py::test_working_order_delete_is_superadmin_only_and_dependency_safe` | Additional HEAD baseline | AssertionError: assert 401 == 403 |
| `test_production_cleanup.py::test_payment_summary_uses_authorized_final_ocs` | Additional HEAD baseline | assert 401 == 200 |
| `test_production_cleanup.py::test_confirmation_origin_contract_distinguishes_linked_and_historical` | New regression R7 | 409 null data; subsequent NoneType access (R7) |
| `test_user_invitation.py::test_invited_user_uses_existing_customer_assignment_model` | Additional HEAD baseline | assert 422 == 201 |

### Initial dirty inventory and final preservation check

At the beginning there were **46 dirty paths: 11 modified tracked files and 35 untracked files**. The index was empty; existing main/HEAD remained unchanged. The inventory includes all prior implementation, reports and the unrelated quotation template. The report is the sole new versionable path from Batch 3; final hashes/status are recorded after the last report edits.

```text
 M backend/app/finance/routes.py
 M backend/app/finance/service.py
 M backend/app/orders/routes.py
 M backend/app/services/business_logic.py
 M backend/tests/test_api.py
 M backend/tests/test_business_restructure.py
 M frontend/src/layouts/shell.ts
 M frontend/src/pages/incentive-configurator.ts
 M frontend/src/state/store.ts
 M frontend/src/styles/main.css
 M templates/quotation/quotation.html
?? backend/app/finance/calculation.py
?? backend/app/finance/commission_view.py
?? backend/app/finance/dates.py
?? backend/app/finance/ledger.py
?? backend/app/finance/publication.py
?? backend/app/finance/receipt_policy.py
?? backend/app/finance/settlements.py
?? backend/tests/test_commission_calculation.py
?? backend/tests/test_commission_ledger.py
?? backend/tests/test_commission_lifecycle.py
?? backend/tests/test_commission_remediation_batch1.py
?? backend/tests/test_commission_remediation_batch2.py
?? backend/tests/test_commission_settlements.py
?? backend/tests/test_commission_workspace.py
?? docs/audit/moneda-commission-final-release-readiness-report.md
?? docs/audit/moneda-commission-remediation-batch1-report.md
?? docs/audit/moneda-commission-remediation-batch2-report.md
?? docs/audit/moneda-commission-step1-audit.md
?? docs/audit/moneda-commission-step1-implementation-plan.md
?? docs/audit/moneda-commission-step2-calculation-report.md
?? docs/audit/moneda-commission-step3-lifecycle-report.md
?? docs/audit/moneda-commission-step4-ledger-report.md
?? docs/audit/moneda-commission-step5-settlement-report.md
?? docs/audit/moneda-commission-step6-ui-validation-report.md
?? docs/audit/moneda-commission-system-current-state.md
?? docs/audit/moneda-commission-system-flowcharts.md
?? docs/audit/moneda-commission-system-redesign-proposal.md
?? frontend/src/api/commission.ts
?? frontend/src/pages/commission-workspace.ts
?? frontend/src/styles/commission.css
?? frontend/src/utils/commission-display.ts
?? frontend/tests/commission-browser-fixture.ts
?? frontend/tests/commission-browser.html
?? frontend/tests/commission-browser.mjs
?? frontend/tests/commission-display.test.mjs
```

### Minimal R1 reproduction

After the isolation prelude, the following core probe was run in both the active worktree and untouched reference (identical synthetic inputs; no configured database). It demonstrates partial mutation before validation failure, not a migration performed by this audit:

```python
from copy import deepcopy
from app.repositories.store import MemoryStore, utcnow
from app.finance.service import repair_payment_states
for missing in ('invoice_currency', 'receipt_currency'):
    store = MemoryStore()
    store.insert_one('orders', {
        '_id': 'synthetic-order', 'record_type': 'ORDER', 'status': 'Working',
        'order_amount': 100, 'payment_terms': 'POD', 'materials_ready_for_dispatch': True,
        **({'currency': 'EUR'} if missing == 'receipt_currency' else {})})
    store.insert_one('payments', {
        '_id': 'synthetic-payment', 'order_id': 'synthetic-order', 'status': 'PAID',
        'amount': 10, 'payment_amount': 10,
        **({'currency': 'EUR'} if missing == 'invoice_currency' else {
            'confirmed_at': utcnow(), 'confirmed_by_user_id': 'synthetic-actor'})})
    before = deepcopy(store._data)
    try:
        repair_payment_states(store)
        outcome = 'returned'
    except Exception as exc:
        outcome = getattr(exc, 'code', type(exc).__name__)
    print(missing, outcome, before != store._data)
```

Active result: invoice case raises `INVOICE_CURRENCY_REVIEW_REQUIRED`; receipt case raises `RECEIPT_CURRENCY_OR_AMOUNT_INVALID`; both have changed in-memory state before failure. HEAD returns normally. The R7 full-suite node ID above is itself an executable reproduction using the same prelude; independent HTTP probes confirmed both list and detail error responses and unchanged order records. One preliminary inline HTTP probe needed its test-helper import path corrected before executing; that setup error is not an application finding or a passing check.

### Final integrity, Git and safety evidence

All **337 pre-existing versionable files remain byte-identical**, with none missing. Only this report was added (338 versionable files total). Every earlier tracked/untracked change remains present, including the source/test/report work from Steps 2-6 and Batches 1-2, all frontend work and the unrelated quotation template. No existing file was edited, reformatted, reverted or replaced. `git diff --check` passed; the report has no trailing whitespace and its Markdown code fences are balanced. Existing Git LF/CRLF notices are normalization notices, not failures.

Final branch: **main**. Final HEAD: **1af03028b1c7784ac428cbc862b485cbb01e5f68**. Final index: **empty**. Final working tree: the same 11 tracked modifications and 35 prior untracked paths, plus this one new untracked report. No Git history/branch operation, reset, clean, stash, stage, commit or push occurred.

No production database access, persistent database changes, migrations, deployment or VPS access occurred. No bank/provider action or real user notification was made. No production/shared connection string was used. The only database mutations were synthetic MemoryStore test/probe records. Temporary HEAD/build/browser artifacts remain outside the repository for inspection; no unrelated resource was removed.

**Validation/reporting complete. NOT READY FOR RELEASE. Stop here; no Batch 4 or remediation was started.**
