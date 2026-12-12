# Moneda commission remediation Batch 7: fresh action authorization

Date: 2026-12-11 (Asia/Calcutta). Existing `main`, HEAD
`1af03028b1c7784ac428cbc862b485cbb01e5f68`. No commit/push.

## Root cause and affected actions

Inspected Batch 3, Batch 4A, Batch 5, Batch 6 and Step 5/6 reports and the current
settlement, reservation, replay and UI paths. The Batch 5 report uses the actual
name `moneda-commission-batch5-mongodb-transaction-validation-report.md`; the
request's extra `remediation-` filename does not exist.

Existing `project` balance digests detect changed financial projections, and
commands reload authority and acquire source locks inside `atomic`. They are
concurrency markers, not signed actor/action-specific authorizations. UI
`commission-workspace.ts:action` fetched a new balance/state token AFTER the
user confirmed without showing the refreshed facts. Payment completion updated
the settlement by ID without an explicit status/version predicate.

Affected commands: approval, record-payment and unpaid cancellation under both
`/api/commission-settlements` and `/api/v1/commission-settlements`. Linked reversal
continues using its existing policy/token; no reversal policy redesign.

## Authorization design

Added login-protected `POST /commission-settlements/authorize-action` accepting
`action`, `request` and optional `settlement_id`. Issuance is a read-only atomic
snapshot operation. It rechecks active stored Superadmin authority, self-action
rules and the supplied current projection marker. Approval issuance checks the
selected accruals' eligibility, identity/currency match, exact amount and available
balance; payment/cancellation issuance requires a pending
stored settlement. Unsupported fields/actions and malformed selection shapes
are rejected. Final commands still perform their full financial validations.

The established Flask signing dependency, `itsdangerous.URLSafeTimedSerializer`,
signs with the configured server SECRET_KEY and a settlement-specific salt.
There is no new custom cryptographic algorithm. Missing/default development
signing keys fail closed. Maximum signature age is **300 seconds**.

Bound facts:

- Action type, authenticated actor ID and digest of the fresh stored actor
  record (role, active state and permission context included).
- Entire exact request excluding the signature: idempotency key, selected
  accrual IDs, recipient/category, currency, requested exact approval amount and
  balance marker; or payment/cancellation metadata and state marker.
- Deterministic proposed settlement ID for approval, or existing settlement ID
  for completion.
- Current complete settlement record digest (status, lifecycle version, approved
  amount, allocations, prior approval/payment evidence and any stored beneficiary
  reference included).
- Current authoritative projection digest (ledger, reservations, balances,
  workflow/reversal evidence and reconciliation-derived entry state).
- Stored recipient record and existing bank-detail evidence digest. Raw bank
  details are never returned in the authorization response. Changes to any bank
  record conservatively invalidate outstanding authorizations.

Issuance returns a signature plus a minimal current confirmation DTO: settlement
ID, status, lifecycle version, recipient, beneficiary reference, currency and
exact amount. Existing internal recipient identity is the beneficiary reference;
no customer beneficiary mapping or payment destination is invented. The full
signed payload contains hashes/IDs, not bank account values.

Commands verify the signature age and every bound fact inside the transaction
after loading current stored authority and acquiring existing source locks.
Changed facts/actor/action/request reject safely. Existing balance freshness,
eligibility, due-date, exact allocation, self-action, payment-reference uniqueness,
overpayment and customer payout restrictions remain enforced.

## Conditional transition and duplicate handling

New approvals insert deterministic unique settlement IDs with lifecycle version
1, reserving funds under the existing source transaction lock. Competing fresh
keys must still pass the current authoritative availability check; duplicate
IDs cannot create another settlement. Existing records without a lifecycle
version are treated as version 0, without a migration/backfill.

Completion/cancellation uses a conditional update on ID, current status,
current lifecycle version and current updated_at. Success increments the version;
no match raises `STALE_SETTLEMENT` and aborts the whole transaction, including
already staged movements, reference claims and audits. Ledger writes stay
append-only. No compensating deletion or sequential Mongo fallback was added.

Exact same actor/key/payload retries return the original committed record before
revalidating an expired signature, preserving recovery after a lost response
without another financial effect. A replay with a changed key/body/action or
actor is rejected. Reissuing a different signature under an already-used key
does not bypass the existing request hash. Expired authorizations for uncommitted
actions reject. This distinction preserves idempotency rather than falsely
reporting every harmless committed replay as a new payment attempt.

## UI behavior

Opening approval/payment review first refreshes authoritative facts. Changed
display facts produce a visible warning and require review again. Current status
and beneficiary reference are shown; payment amount/currency and approval amount
input remain explicit. Final submission refreshes again, obtains the signed
authorization and shows a final native confirmation with current server amount,
currency, recipient/beneficiary reference, status, settlement ID and version.
Declining sends no approval/payment mutation. Facts changing afterward cause the
backend to reject; tokens are not silently swapped after that final confirmation.
Double-submit disabling and the same per-dialog idempotency key remain intact.
Ambiguous errors disable submission and require workspace review.

## Files changed

- `backend/app/finance/settlements.py`: issuance, verification and conditional transition.
- `backend/app/finance/routes.py`: authenticated authorization endpoint.
- `backend/tests/test_commission_settlements.py`: existing test request helpers/API
  flow updated for required signatures; financial assertions retained.
- `backend/tests/test_commission_remediation_batch7.py`: focused signature/state tests.
- `frontend/src/api/commission.ts`: authorization call contract.
- `frontend/src/pages/commission-workspace.ts`: refresh and explicit final confirmation.
- `frontend/tests/commission-browser-fixture.ts`: synthetic authorization response/changed facts.
- `frontend/tests/commission-browser.mjs`: async dialog, declined confirmation and freshness checks.
- `docs/audit/moneda-commission-remediation-batch7-report.md`: this report.

## Validation and baseline

All backend execution used the established offline prelude from Batch 5: dotenv
disabled, provider/Mongo environment cleared, synthetic test keys, empty Mongo
URI, Temp document paths and denied outbound sockets. Only disposable
MemoryStore data and mocked clients were used. There was no Mongo integration
execution and no real bank/provider action.

Focused command selects `test_commission_remediation_batch7.py`,
`test_commission_settlements.py`, `test_commission_workspace.py` with
`-q --tb=short --show-capture=no -p no:cacheprovider`. Broad command adds lifecycle,
ledger and remediation Batches 1, 2, 4A and 6. Full isolated invocation scripts
are retained in Temp as `moneda-batch7-run.py` and `moneda-batch7-regression.py`.

New tests cover request amount/currency/recipient changes; stored amount,
currency, recipient, beneficiary, approval evidence, status/version changes;
bank evidence changes; wrong/removed/forged/expired signatures; wrong actor,
demoted/inactive authority; wrong action; exact idempotent retries; changed-key
replay; conditional-update mismatch rollback; and concurrent replay in MemoryStore.
Existing tests retain partial settlement/remainder, overpayment, concurrent
approval/payment/reversal, customer denial, append-only accruals and reconciliation.

An initial run had five test-adaptation failures: two API fixtures signed with
the isolated non-Flask key rather than the app's TestConfig key, and three
denied-role fixtures attempted issuance before testing the denied API. API
fixtures now use the real issuance endpoint; denied-role helpers use deliberately
invalid signatures. No production validator was relaxed. These were new fixture
adaptation failures, not classified as baseline failures. Subsequent focused
run: **111 passed in 16.80 seconds** before the last eight test cases.

Frontend commands: `node --test tests/*.test.mjs`, `npx tsc --noEmit`,
`npx vite build --outDir <Temp output directory>` and
`node tests/commission-browser.mjs`, run from frontend. Node tests: **33 passed**.
Initial TypeScript/build passed; initial Chromium: **28 checks passed**. Builds
use Temp output without emptying existing repository artifacts. Existing large
bundle warning remains, outside this scope. Final rerun results follow below.

## Remaining limitations and safety

Batch 5 real Mongo rollback/conflict/retry/failover validation remains
**NOT VERIFIED**. Thread tests prove only MemoryStore's in-process lock model.
The existing source-lock/session transaction design and unique identities are
retained; this batch does not certify multi-worker Mongo operation. Snapshot
transactions also do not establish serializable locking of every external
identity/bank-policy edit: those future mutation paths must coordinate if stronger
cross-document concurrent-edit guarantees are required. Authorization binds the
current transaction snapshot and rejects observed fact changes.

Signing requires a strong, stable configured application SECRET_KEY; rotation
invalidates outstanding signatures. The 5-minute lifetime requires synchronized
server clocks. Global projection/bank-digest invalidation can conservatively
require refresh after unrelated changes. No projection scaling change was made.

Customer payouts remain blocked by existing unverified-beneficiary and eligibility
policy reasons. Rates, currency, due dates, receipt/GPS/authentication and payout
policies were not changed. No external side-effect recovery, startup sequencing,
quarantine, infrastructure or deployment safeguard work was started.

No production/shared database access, persistent data change, migration, deployment,
commit or push occurred. All changes remain on existing main; stop after Batch 7.

## Final results and preservation

| Check | Result |
| --- | --- |
| Final focused authorization/settlement/workspace tests | **119 passed**, 21.55 seconds, including 35 new Batch 7 cases. |
| Broad commission/lifecycle/ledger/reversal/access regression | **527 passed**, 232.33 seconds. This run includes the earlier 27 Batch 7 cases; the last eight and the final issuance amount/identity validation are covered by the final focused run. Counts overlap and are not additive. |
| Frontend Node tests | **33 passed**. |
| Final TypeScript/build | Passed; 1,606 modules; main chunk 552.02 kB / 144.31 kB gzip. Existing >500 kB warning retained. |
| Final synthetic Chromium | **29 checks passed**, including declined final confirmation and changed-facts warning; no JS exceptions. Screenshots retained under Temp `moneda-commission-ui-75jSBt`. |
| Python syntax and diff whitespace | Passed. |

No failures, skips or deselections were reported in either final backend run.
These selected suites passed in the earlier documented baseline; no new
application failure remains in the selection. The broader original 42 Batch 3
baseline failures were not rerun or claimed fixed. Batch 6 compatibility tests
remain passing within the broad selection.

The pre-batch manifest contains **343 versionable files**. None is missing.
Exactly the seven existing source/test paths listed above changed; **336 files
remain byte-identical**. Exactly two new paths were added: the Batch 7 focused
test and this report. All earlier tracked/untracked changes are retained,
including startup/OC fixes, frontend work, reports and unrelated template edits.
Final branch is **main**, HEAD unchanged, index empty. No branch/history/discard
operation occurred. **Stopped after Batch 7; no release approval claimed.**
